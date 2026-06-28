/**
  ******************************************************************************
  * @file    signal_gen.h
  * @brief   信号发生器模块：DAC 波表生成、频率/幅值设置、输出控制。
  *          支持正弦波、方波、三角波，0~3.3V 单极性输出。
  ******************************************************************************
  */
#ifndef __SIGNAL_GEN_H__
#define __SIGNAL_GEN_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

/* 波形类型 */
typedef enum {
  SIGGEN_WAVE_SINE = 0,
  SIGGEN_WAVE_SQUARE,
  SIGGEN_WAVE_TRIANGLE
} siggen_wave_t;

/* 配置结构体 */
typedef struct {
  siggen_wave_t wave;
  uint32_t freq_hz;
  uint16_t vpp_mv;       /* 峰峰值，单位 mV */
  uint16_t offset_mv;   /* 直流偏置，单位 mV */
  uint8_t running;
} siggen_config_t;

extern siggen_config_t siggen_cfg;

/* 接口函数 */
void siggen_init(void);
void siggen_start(void);
void siggen_stop(void);
void siggen_process(void);

/**
 * @brief  配置信号发生器
 * @param  wave: 波形类型 (SINE/SQUARE/TRIANGLE)
 * @param  freq_hz: 输出频率 Hz
 * @param  vpp_mv: 峰峰值 mV (0~3300)
 * @param  offset_mv: 直流偏置 mV (0~3300)
 * @retval 0: 成功; -1: 参数超出范围
 */
int siggen_configure(siggen_wave_t wave, uint32_t freq_hz, uint16_t vpp_mv, uint16_t offset_mv);

#ifdef __cplusplus
}
#endif
#endif /* __SIGNAL_GEN_H__ */