/**
  ******************************************************************************
  * @file    tim.h
  * @brief   TIM3 (ADC 采样节拍) 与 TIM6 (DAC 输出节拍) 初始化与变速接口
  ******************************************************************************
  */
#ifndef __TIM_H__
#define __TIM_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

extern TIM_HandleTypeDef htim3;
extern TIM_HandleTypeDef htim6;

void MX_TIM3_Init(void);
void MX_TIM6_Init(void);

/* 运行时修改更新频率（仅改 PSC/ARR，不改系统主时钟） */
void tim3_set_rate(uint32_t sample_rate_hz);
void tim6_set_rate(uint32_t update_rate_hz);

#ifdef __cplusplus
}
#endif
#endif /* __TIM_H__ */
