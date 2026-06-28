/**
  ******************************************************************************
  * @file    dma.c
  * @brief   DMA1 通道初始化：ADC1(Ch1)/DAC1_Ch1(Ch2)/USART1_TX(Ch4)
  *          G4 经 DMAMUX 路由，通道号可任选，此处按 CubeMX 常规分配。
  ******************************************************************************
  */
#include "dma.h"

DMA_HandleTypeDef hdma_adc1;       /* DMA1_Channel1 : ADC1 循环    */
DMA_HandleTypeDef hdma_dac1_ch1;   /* DMA1_Channel2 : DAC1_Ch1 循环*/
DMA_HandleTypeDef hdma_usart1_tx;  /* DMA1_Channel4 : USART1 TX    */

void MX_DMA_Init(void)
{
  __HAL_RCC_DMAMUX1_CLK_ENABLE();
  __HAL_RCC_DMA1_CLK_ENABLE();

  /* ADC1 -> DMA1_Channel1, 外设->内存, 半字, 循环 */
  hdma_adc1.Instance = DMA1_Channel1;
  hdma_adc1.Init.Request = DMA_REQUEST_ADC1;
  hdma_adc1.Init.Direction = DMA_PERIPH_TO_MEMORY;
  hdma_adc1.Init.PeriphInc = DMA_PINC_DISABLE;
  hdma_adc1.Init.MemInc = DMA_MINC_ENABLE;
  hdma_adc1.Init.PeriphDataAlignment = DMA_PDATAALIGN_HALFWORD;
  hdma_adc1.Init.MemDataAlignment = DMA_MDATAALIGN_HALFWORD;
  hdma_adc1.Init.Mode = DMA_CIRCULAR;
  hdma_adc1.Init.Priority = DMA_PRIORITY_HIGH;
  if (HAL_DMA_Init(&hdma_adc1) != HAL_OK) { Error_Handler(); }
  HAL_NVIC_SetPriority(DMA1_Channel1_IRQn, 5, 0);
  HAL_NVIC_EnableIRQ(DMA1_Channel1_IRQn);

  /* DAC1_Ch1 -> DMA1_Channel2, 内存->外设, STM32G4 DAC 只接受 WORD 访问 */
  hdma_dac1_ch1.Instance = DMA1_Channel2;
  hdma_dac1_ch1.Init.Request = DMA_REQUEST_DAC1_CHANNEL1;
  hdma_dac1_ch1.Init.Direction = DMA_MEMORY_TO_PERIPH;
  hdma_dac1_ch1.Init.PeriphInc = DMA_PINC_DISABLE;
  hdma_dac1_ch1.Init.MemInc = DMA_MINC_ENABLE;
  hdma_dac1_ch1.Init.PeriphDataAlignment = DMA_PDATAALIGN_WORD;
  hdma_dac1_ch1.Init.MemDataAlignment = DMA_MDATAALIGN_HALFWORD;
  hdma_dac1_ch1.Init.Mode = DMA_CIRCULAR;
  hdma_dac1_ch1.Init.Priority = DMA_PRIORITY_MEDIUM;
  if (HAL_DMA_Init(&hdma_dac1_ch1) != HAL_OK) { Error_Handler(); }
  HAL_NVIC_SetPriority(DMA1_Channel2_IRQn, 6, 0);
  HAL_NVIC_EnableIRQ(DMA1_Channel2_IRQn);

  /* USART1_TX -> DMA1_Channel4, 内存->外设, 字节, 单次 */
  hdma_usart1_tx.Instance = DMA1_Channel4;
  hdma_usart1_tx.Init.Request = DMA_REQUEST_USART1_TX;
  hdma_usart1_tx.Init.Direction = DMA_MEMORY_TO_PERIPH;
  hdma_usart1_tx.Init.PeriphInc = DMA_PINC_DISABLE;
  hdma_usart1_tx.Init.MemInc = DMA_MINC_ENABLE;
  hdma_usart1_tx.Init.PeriphDataAlignment = DMA_PDATAALIGN_BYTE;
  hdma_usart1_tx.Init.MemDataAlignment = DMA_MDATAALIGN_BYTE;
  hdma_usart1_tx.Init.Mode = DMA_NORMAL;
  hdma_usart1_tx.Init.Priority = DMA_PRIORITY_LOW;
  if (HAL_DMA_Init(&hdma_usart1_tx) != HAL_OK) { Error_Handler(); }
  HAL_NVIC_SetPriority(DMA1_Channel4_IRQn, 7, 0);
  HAL_NVIC_EnableIRQ(DMA1_Channel4_IRQn);
}
