/**
  ******************************************************************************
  * @file    dac.h
  * @brief   DAC1 通道1 (PA4) 初始化，TIM6 触发
  ******************************************************************************
  */
#ifndef __DAC_H__
#define __DAC_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

extern DAC_HandleTypeDef hdac1;

void MX_DAC1_Init(void);

#ifdef __cplusplus
}
#endif
#endif /* __DAC_H__ */
