/**
  ******************************************************************************
  * @file    dma.h
  * @brief   DMA1 controller initialization (channels for ADC1/DAC1/USART1).
  ******************************************************************************
  */
#ifndef __DMA_H__
#define __DMA_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

extern DMA_HandleTypeDef hdma_adc1;
extern DMA_HandleTypeDef hdma_dac1_ch1;
extern DMA_HandleTypeDef hdma_usart1_tx;

void MX_DMA_Init(void);

#ifdef __cplusplus
}
#endif
#endif /* __DMA_H__ */
