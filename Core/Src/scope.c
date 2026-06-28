/**
  ******************************************************************************
  * @file    scope.c
  * @brief   示波器核心实现：TIM3+ADC1+DMA 采样，DMA 半满/全满回调置标志，
  *          主循环中处理触发检测、截帧、准备上传帧。仅支持上升沿触发。
  ******************************************************************************
  */
#include "scope.h"
#include "adc.h"
#include "tim.h"
#include "dma.h"
#include <string.h>

#define SCOPE_DMA_SAMPLES    1024U
#define SCOPE_FRAME_POINTS   512U

/* ADC DMA 循环缓冲区（必须全局/静态分配） */
static uint16_t adc_dma_buf[SCOPE_DMA_SAMPLES];

/* 已截帧的波形数据 */
static uint16_t frame_buf[SCOPE_FRAME_POINTS];
static uint16_t frame_trigger_index = 0xFFFFU;
static uint16_t frame_flags = 0;
static volatile uint8_t frame_ready = 0;

/* 内部状态 */
static scope_state_t scope_state = SCOPE_STOPPED;
static volatile uint8_t dma_half_flag = 0;   /* 半满就绪 */
static volatile uint8_t dma_full_flag = 0;   /* 全满就绪 */
static volatile uint8_t single_done_flag = 0;

/* 全局配置（其他模块可通过 extern 访问） */
scope_config_t scope_cfg = {
  .sample_rate_hz = 10000U,
  .trigger_mode = SCOPE_TRIGGER_AUTO,
  .trigger_level_adc = 2048U,
  .running = 0,
  .flags = 0
};

/* ---- DMA 回调（ISR 中调用，仅置标志） ---- */

void HAL_ADC_ConvHalfCpltCallback(ADC_HandleTypeDef* hadc)
{
  (void)hadc;
  dma_half_flag = 1;
}

void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef* hadc)
{
  (void)hadc;
  dma_full_flag = 1;
}

/* ---- 触发检测 ---- */

/* 上升沿触发：查找缓冲区中第一个从低到高越过阈值的位置 */
static uint16_t find_rising_edge(const uint16_t *buf, uint16_t len, uint16_t thresh)
{
  for (uint16_t i = 1; i < len; i++) {
    if (buf[i-1] < thresh && buf[i] >= thresh) {
      return i;
    }
  }
  return 0xFFFFU;
}

/* ---- 帧准备（在 scope_process 中主循环调用） ---- */

static void prepare_frame(const uint16_t *src, uint16_t trig_idx, uint8_t triggered)
{
  memcpy(frame_buf, src, SCOPE_FRAME_POINTS * sizeof(uint16_t));
  frame_trigger_index = triggered ? trig_idx : 0xFFFFU;
  frame_flags = scope_cfg.flags;
  if (triggered) frame_flags |= 0x0002U;  /* bit1: triggered */
  frame_ready = 1;
}

/* ---- 公开接口 ---- */

void scope_init(void)
{
  scope_cfg.sample_rate_hz = 10000U;
  scope_cfg.trigger_mode = SCOPE_TRIGGER_AUTO;
  scope_cfg.trigger_level_adc = 2048U;
  scope_cfg.running = 0;
  scope_cfg.flags = 0;
  scope_state = SCOPE_STOPPED;
  dma_half_flag = 0;
  dma_full_flag = 0;
  single_done_flag = 0;
}

void scope_start(void)
{
  if (scope_cfg.running) return;

  dma_half_flag = 0;
  dma_full_flag = 0;
  single_done_flag = 0;
  frame_ready = 0;

  /* 启动 TIM3 产生采样触发脉冲 */
  HAL_TIM_Base_Start(&htim3);
  /* 启动 ADC + DMA（循环模式） */
  HAL_ADC_Start_DMA(&hadc1, (uint32_t*)adc_dma_buf, SCOPE_DMA_SAMPLES);

  scope_state = SCOPE_WAIT_FRAME;
  scope_cfg.running = 1;
  scope_cfg.flags |= 0x0001U;  /* bit0: sampling */
}

void scope_stop(void)
{
  if (!scope_cfg.running) return;

  HAL_ADC_Stop_DMA(&hadc1);
  HAL_TIM_Base_Stop(&htim3);

  scope_state = SCOPE_STOPPED;
  scope_cfg.running = 0;
  scope_cfg.flags &= ~0x0001U;
}

void scope_set_sample_rate(uint32_t hz)
{
  scope_cfg.sample_rate_hz = hz;
  /* 若示波器正在运行，立即更新 TIM3 以改变采样率 */
  if (scope_cfg.running) {
    tim3_set_rate(hz);
  }
}

void scope_set_trigger(scope_trigger_mode_t mode, uint16_t level_adc)
{
  /* 触发器和触发电平在 scope_process 中被使用，此处仅存储 */
  scope_cfg.trigger_mode = mode;
  scope_cfg.trigger_level_adc = level_adc;
}

/* 主循环每轮调用：检查 DMA 事件、查找触发、准备帧 */
void scope_process(void)
{
  if (!scope_cfg.running || scope_state == SCOPE_STOPPED) return;

  /* 获取 DMA 半满/全满事件 */
  uint8_t got_half = dma_half_flag;
  uint8_t got_full = dma_full_flag;
  const uint16_t *src = NULL;

  if (got_half) {
    dma_half_flag = 0;
    src = &adc_dma_buf[0];
  } else if (got_full) {
    dma_full_flag = 0;
    src = &adc_dma_buf[SCOPE_FRAME_POINTS];
  }

  if (!src) return;

  /* 上一帧还未发送，跳过本轮 */
  if (frame_ready) return;

  /* 上升沿触发检测 */
  uint16_t trig_idx = find_rising_edge(src, SCOPE_FRAME_POINTS, scope_cfg.trigger_level_adc);
  uint8_t triggered = (trig_idx != 0xFFFFU);

  switch (scope_cfg.trigger_mode) {
    case SCOPE_TRIGGER_AUTO:
      /* AUTO: 无论是否触发都输出（保证屏幕不断刷新） */
      prepare_frame(src, trig_idx, triggered);
      break;

    case SCOPE_TRIGGER_NORMAL:
      /* NORMAL: 只有触发才输出，否则丢弃 */
      if (triggered) {
        prepare_frame(src, trig_idx, 1);
      }
      break;

    case SCOPE_TRIGGER_SINGLE:
      /* SINGLE: 触发一次后自动停止 */
      if (single_done_flag) break;
      if (triggered) {
        prepare_frame(src, trig_idx, 1);
        single_done_flag = 1;
        scope_cfg.flags |= 0x0004U;  /* bit2: single done */
      }
      break;
  }
}

/* ---- 帧查询接口 ---- */
uint8_t scope_frame_ready(void)        { return frame_ready; }
const uint16_t *scope_get_frame_data(void)  { return frame_buf; }
uint16_t scope_get_frame_points(void)  { return SCOPE_FRAME_POINTS; }
uint16_t scope_get_trigger_index(void) { return frame_trigger_index; }
uint16_t scope_get_flags(void)         { return frame_flags; }
void scope_clear_frame_ready(void)     { frame_ready = 0; }