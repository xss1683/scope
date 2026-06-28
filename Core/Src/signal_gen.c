/**
  ******************************************************************************
  * @file    signal_gen.c
  * @brief   信号发生器：TIM6+DAC1+DMA 输出正弦/方波/三角波。
  *          纯整数运算，无浮点依赖，避免 FPU/libm 问题。
  ******************************************************************************
  */
#include "signal_gen.h"
#include "dac.h"
#include "tim.h"
#include "dma.h"

#define SIGGEN_TABLE_POINTS   256U
#define VREF_MV               3300U
#define DAC_MAX               4095U

/* Q15 正弦表 (-32767..32767 对应 -1..1)，256 点 */
static const int16_t sine_q15[256] = {
    0, 804, 1607, 2410, 3211, 4011, 4807, 5601,
    6392, 7179, 7961, 8739, 9511, 10278, 11038, 11792,
    12539, 13278, 14009, 14732, 15446, 16150, 16845, 17530,
    18204, 18867, 19519, 20159, 20787, 21402, 22004, 22594,
    23169, 23731, 24278, 24811, 25329, 25831, 26318, 26789,
    27244, 27683, 28105, 28510, 28897, 29268, 29621, 29955,
    30272, 30571, 30851, 31113, 31356, 31580, 31785, 31970,
    32137, 32284, 32412, 32520, 32609, 32678, 32727, 32757,
    32767, 32757, 32727, 32678, 32609, 32520, 32412, 32284,
    32137, 31970, 31785, 31580, 31356, 31113, 30851, 30571,
    30272, 29955, 29621, 29268, 28897, 28510, 28105, 27683,
    27244, 26789, 26318, 25831, 25329, 24811, 24278, 23731,
    23169, 22594, 22004, 21402, 20787, 20159, 19519, 18867,
    18204, 17530, 16845, 16150, 15446, 14732, 14009, 13278,
    12539, 11792, 11038, 10278, 9511, 8739, 7961, 7179,
    6392, 5601, 4807, 4011, 3211, 2410, 1607, 804,
    0, -804, -1607, -2410, -3211, -4011, -4807, -5601,
    -6392, -7179, -7961, -8739, -9511, -10278, -11038, -11792,
    -12539, -13278, -14009, -14732, -15446, -16150, -16845, -17530,
    -18204, -18867, -19519, -20159, -20787, -21402, -22004, -22594,
    -23169, -23731, -24278, -24811, -25329, -25831, -26318, -26789,
    -27244, -27683, -28105, -28510, -28897, -29268, -29621, -29955,
    -30272, -30571, -30851, -31113, -31356, -31580, -31785, -31970,
    -32137, -32284, -32412, -32520, -32609, -32678, -32727, -32757,
    -32767, -32757, -32727, -32678, -32609, -32520, -32412, -32284,
    -32137, -31970, -31785, -31580, -31356, -31113, -30851, -30571,
    -30272, -29955, -29621, -29268, -28897, -28510, -28105, -27683,
    -27244, -26789, -26318, -25831, -25329, -24811, -24278, -23731,
    -23169, -22594, -22004, -21402, -20787, -20159, -19519, -18867,
    -18204, -17530, -16845, -16150, -15446, -14732, -14009, -13278,
    -12539, -11792, -11038, -10278, -9511, -8739, -7961, -7179,
    -6392, -5601, -4807, -4011, -3211, -2410, -1607, -804,
};

/* DAC 波表缓冲区 */
static uint16_t dac_table[SIGGEN_TABLE_POINTS];

siggen_config_t siggen_cfg = {
  .wave = SIGGEN_WAVE_SINE,
  .freq_hz = 1000U,
  .vpp_mv = 2000U,
  .offset_mv = 1650U,
  .running = 0
};

extern DAC_HandleTypeDef hdac1;
extern DMA_HandleTypeDef hdma_dac1_ch1;
extern TIM_HandleTypeDef htim6;

/* 纯整数波表重建 */
static void siggen_rebuild_table(void)
{
  uint32_t vpp_mv   = siggen_cfg.vpp_mv;
  uint32_t offset_mv = siggen_cfg.offset_mv;

  /* 钳位：确保波形不超出 0~3.3V */
  if (offset_mv < vpp_mv / 2U)  offset_mv = vpp_mv / 2U;
  if (offset_mv + vpp_mv / 2U > VREF_MV) offset_mv = VREF_MV - vpp_mv / 2U;

  uint32_t center = offset_mv * DAC_MAX / VREF_MV;             /* 直流偏置 DAC 码 */
  uint32_t half   = (vpp_mv / 2U) * DAC_MAX / VREF_MV;         /* 半幅 DAC 码 */

  for (uint16_t i = 0; i < SIGGEN_TABLE_POINTS; i++) {
    int32_t val;
    switch (siggen_cfg.wave) {
      case SIGGEN_WAVE_SINE:
        val = (int32_t)center + (int32_t)(half * sine_q15[i]) / 32767;
        break;
      case SIGGEN_WAVE_SQUARE:
        val = (int32_t)((i < 128) ? center + half : center - half);
        break;
      case SIGGEN_WAVE_TRIANGLE: {
        /* 上升沿 0..127, 下降沿 128..255 */
        int32_t ramp;
        if (i < 128) {
          ramp = (int32_t)half * (int32_t)(2 * i - 128) / 128;
        } else {
          ramp = (int32_t)half * (int32_t)(384 - 2 * i) / 128;
        }
        val = (int32_t)center + ramp;
        break;
      }
      default:
        val = (int32_t)center;
    }
    if (val < 0) val = 0;
    if (val > (int32_t)DAC_MAX) val = DAC_MAX;
    dac_table[i] = (uint16_t)val;
  }
}

/* 根据输出频率设置 TIM6 更新率 */
static void siggen_apply_timer_rate(void)
{
  uint32_t update_rate = siggen_cfg.freq_hz * SIGGEN_TABLE_POINTS;
  tim6_set_rate(update_rate);
}

void siggen_init(void)
{
  siggen_cfg.wave = SIGGEN_WAVE_SINE;
  siggen_cfg.freq_hz = 1000U;
  siggen_cfg.vpp_mv = 2000U;
  siggen_cfg.offset_mv = 1650U;
  siggen_cfg.running = 0;
  siggen_rebuild_table();
  siggen_apply_timer_rate();  /* 确保 TIM6 速率与默认配置匹配 */
}

void siggen_start(void)
{
  if (siggen_cfg.running) return;

  /* 确保 TIM6 速率匹配当前频率配置 */
  siggen_apply_timer_rate();

  /* 先启动定时器 */
  HAL_TIM_Base_Start(&htim6);

  /* 使用 HAL_DAC_Start_DMA：正确配置 12-bit 右对齐 + DMA WORD 外设访问 */
  if (HAL_DAC_Start_DMA(&hdac1, DAC_CHANNEL_1,
                        (uint32_t*)dac_table, SIGGEN_TABLE_POINTS,
                        DAC_ALIGN_12B_R) != HAL_OK) {
    HAL_TIM_Base_Stop(&htim6);
    return;
  }
  siggen_cfg.running = 1;
}

void siggen_stop(void)
{
  if (!siggen_cfg.running) return;
  HAL_DAC_Stop_DMA(&hdac1, DAC_CHANNEL_1);
  HAL_TIM_Base_Stop(&htim6);
  siggen_cfg.running = 0;
}

int siggen_configure(siggen_wave_t wave, uint32_t freq_hz, uint16_t vpp_mv, uint16_t offset_mv)
{
  if (vpp_mv > 3300U) return -1;
  if (offset_mv > 3300U) return -1;
  if (offset_mv + vpp_mv / 2U > 3300U) return -1;
  if (freq_hz < 1U || freq_hz > 50000U) return -1;

  uint8_t was_running = siggen_cfg.running;

  /* 若正在运行，先停止，修改参数后重新启动 */
  if (was_running) {
    siggen_stop();
  }

  siggen_cfg.wave = wave;
  siggen_cfg.freq_hz = freq_hz;
  siggen_cfg.vpp_mv = vpp_mv;
  siggen_cfg.offset_mv = offset_mv;

  siggen_rebuild_table();

  if (was_running) {
    siggen_start();
  }
  return 0;
}

void siggen_process(void) { /* 无主动任务 */ }