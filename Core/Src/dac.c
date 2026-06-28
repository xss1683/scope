/**
  ******************************************************************************
  * @file    dac.c
  * @brief   DAC1 通道1(PA4) 初始化, 由 TIM6 TRGO 触发, 输出缓冲使能。
  ******************************************************************************
  */
#include "dac.h"

DAC_HandleTypeDef hdac1;

void MX_DAC1_Init(void)
{
  DAC_ChannelConfTypeDef ch = {0};

  hdac1.Instance = DAC1;
  if (HAL_DAC_Init(&hdac1) != HAL_OK) { Error_Handler(); }

  ch.DAC_Trigger = DAC_TRIGGER_T6_TRGO;
  ch.DAC_OutputBuffer = DAC_OUTPUTBUFFER_ENABLE;
  ch.DAC_ConnectOnChipPeripheral = DAC_CHIPCONNECT_EXTERNAL;  /* 必须显式设置：零值不匹配任何有效枚举 */
  ch.DAC_UserTrimming = DAC_TRIMMING_FACTORY;
  ch.DAC_HighFrequency = DAC_HIGH_FREQUENCY_INTERFACE_MODE_AUTOMATIC;
  if (HAL_DAC_ConfigChannel(&hdac1, &ch, DAC_CHANNEL_1) != HAL_OK) { Error_Handler(); }
}
