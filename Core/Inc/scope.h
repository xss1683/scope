/**
  ******************************************************************************
  * @file    scope.h
  * @brief   示波器模块：ADC DMA 采样、触发检测、帧打包。
  *          采样缓冲区 1024 点，输出帧 512 点。
  ******************************************************************************
  */
#ifndef __SCOPE_H__
#define __SCOPE_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

/* 触发模式 */
typedef enum {
  SCOPE_TRIGGER_AUTO = 0,
  SCOPE_TRIGGER_NORMAL,
  SCOPE_TRIGGER_SINGLE
} scope_trigger_mode_t;

/* 采样率档位 (Hz) */
typedef enum {
  SCOPE_RATE_1K   = 1000,
  SCOPE_RATE_10K  = 10000,
  SCOPE_RATE_50K  = 50000,
  SCOPE_RATE_100K = 100000
} scope_sample_rate_t;

/* 示波器状态 */
typedef enum {
  SCOPE_STOPPED = 0,
  SCOPE_ARMED,
  SCOPE_WAIT_FRAME,
  SCOPE_FRAME_READY,
  SCOPE_SINGLE_DONE
} scope_state_t;

/* 全局配置结构体（其他模块可通过 extern ��问） */
typedef struct {
  uint32_t sample_rate_hz;
  scope_trigger_mode_t trigger_mode;
  uint16_t trigger_level_adc;  /* 0~4095 */
  uint8_t running;
  uint16_t flags;
} scope_config_t;

extern scope_config_t scope_cfg;

/* 接口函数 */
void scope_init(void);
void scope_start(void);
void scope_stop(void);
void scope_process(void);
void scope_set_sample_rate(uint32_t hz);
void scope_set_trigger(scope_trigger_mode_t mode, uint16_t level_adc);

/* 帧查询接口 */
uint8_t scope_frame_ready(void);
const uint16_t *scope_get_frame_data(void);
uint16_t scope_get_frame_points(void);
uint16_t scope_get_trigger_index(void);
uint16_t scope_get_flags(void);
void scope_clear_frame_ready(void);

#ifdef __cplusplus
}
#endif
#endif /* __SCOPE_H__ */