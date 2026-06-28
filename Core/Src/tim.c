/**
  ******************************************************************************
  * @file    tim.c
  * @brief   TIM3(ADC 采样节拍) 与 TIM6(DAC 输出节拍) 初始化及运行时变速。
  *          定时器时钟 = APB1 = 170MHz(APB1 预分频为1时等于HCLK)。
  *          采样率/输出率调整只改 PSC/ARR, 不动系统主时钟。
  ******************************************************************************
  */
#include "tim.h"

TIM_HandleTypeDef htim3;
TIM_HandleTypeDef htim6;

#define TIM_CLK_HZ   170000000UL

/* 根据目标更新频率计算 PSC/ARR, 保证 ARR 落在 16 位范围内 */
static void compute_rate(uint32_t rate, uint16_t *psc, uint16_t *arr)
{
  uint32_t p = 0U;
  uint32_t a;
  if (rate == 0U) { rate = 1U; }
  do {
    a = TIM_CLK_HZ / (rate * (p + 1U));
    if (a == 0U) { a = 1U; }
    if (a <= 65536U) { break; }
    p++;
  } while (p < 65535U);
  *psc = (uint16_t)p;
  *arr = (uint16_t)(a - 1U);
}

void MX_TIM3_Init(void)
{
  TIM_MasterConfigTypeDef sMaster = {0};

  htim3.Instance = TIM3;
  htim3.Init.Prescaler = 0U;
  htim3.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim3.Init.Period = 16999U;            /* 默认 10 kS/s */
  htim3.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim3.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
  if (HAL_TIM_Base_Init(&htim3) != HAL_OK) { Error_Handler(); }

  sMaster.MasterOutputTrigger = TIM_TRGO_UPDATE;
  sMaster.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim3, &sMaster) != HAL_OK) { Error_Handler(); }
}

void MX_TIM6_Init(void)
{
  TIM_MasterConfigTypeDef sMaster = {0};

  htim6.Instance = TIM6;
  htim6.Init.Prescaler = 0U;
  htim6.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim6.Init.Period = 663U;              /* 默认 256k 更新率 -> 1kHz @256点 */
  htim6.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
  if (HAL_TIM_Base_Init(&htim6) != HAL_OK) { Error_Handler(); }

  sMaster.MasterOutputTrigger = TIM_TRGO_UPDATE;
  sMaster.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim6, &sMaster) != HAL_OK) { Error_Handler(); }
}

/* 运行时修改 TIM3 更新频率(ADC 采样率) */
void tim3_set_rate(uint32_t sample_rate_hz)
{
  uint16_t psc, arr;
  compute_rate(sample_rate_hz, &psc, &arr);
  __HAL_TIM_SET_PRESCALER(&htim3, psc);
  __HAL_TIM_SET_AUTORELOAD(&htim3, arr);
  htim3.Instance->EGR = TIM_EGR_UG;      /* 立即重载 */
}

/* 运行时修改 TIM6 更新频率(DAC 每点输出率) */
void tim6_set_rate(uint32_t update_rate_hz)
{
  uint16_t psc, arr;
  compute_rate(update_rate_hz, &psc, &arr);
  __HAL_TIM_SET_PRESCALER(&htim6, psc);
  __HAL_TIM_SET_AUTORELOAD(&htim6, arr);
  htim6.Instance->EGR = TIM_EGR_UG;
}
