/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    stm32g4xx_hal_msp.c
  * @brief   所有外设的 HAL MSP 初始化（除 ADC1 已在 adc.c 中定义）。
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN TD */

/* USER CODE END TD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN Define */

/* USER CODE END Define */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN Macro */

/* USER CODE END Macro */

/* Private variables ---------------------------------------------------------*/
/* USER CODE BEGIN PV */

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* External functions --------------------------------------------------------*/
/* USER CODE BEGIN ExternalFunctions */

/* USER CODE END ExternalFunctions */

/* USER CODE BEGIN 0 */

/* USER CODE END 0 */
/**
  * Initializes the Global MSP.
  */
void HAL_MspInit(void)
{

  /* USER CODE BEGIN MspInit 0 */

  /* USER CODE END MspInit 0 */

  __HAL_RCC_SYSCFG_CLK_ENABLE();
  __HAL_RCC_PWR_CLK_ENABLE();

  /* System interrupt init*/

  /** Disable the internal Pull-Up in Dead Battery pins of UCPD peripheral
  */
  HAL_PWREx_DisableUCPDDeadBattery();

  /* USER CODE BEGIN MspInit 1 */

  /* USER CODE END MspInit 1 */
}

/* USER CODE BEGIN 1 */
/* ---- TIM3 / TIM6 时钟 ---- */
void HAL_TIM_Base_MspInit(TIM_HandleTypeDef *htim) {
  if (htim->Instance == TIM3)   { __HAL_RCC_TIM3_CLK_ENABLE(); }
  else if (htim->Instance == TIM6) { __HAL_RCC_TIM6_CLK_ENABLE(); }
}
void HAL_TIM_Base_MspDeInit(TIM_HandleTypeDef *htim) {
  if (htim->Instance == TIM3)   { __HAL_RCC_TIM3_CLK_DISABLE(); }
  else if (htim->Instance == TIM6) { __HAL_RCC_TIM6_CLK_DISABLE(); }
}
/* ---- DAC1 时钟 + PA4 ---- */
void HAL_DAC_MspInit(DAC_HandleTypeDef *hdac) {
  if (hdac->Instance == DAC1) {
    __HAL_RCC_DAC1_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();
    GPIO_InitTypeDef g = {0};
    g.Pin = GPIO_PIN_4; g.Mode = GPIO_MODE_ANALOG; g.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIOA, &g);
    extern DMA_HandleTypeDef hdma_dac1_ch1;
    __HAL_LINKDMA(hdac, DMA_Handle1, hdma_dac1_ch1);
  }
}
void HAL_DAC_MspDeInit(DAC_HandleTypeDef *hdac) {
  if (hdac->Instance == DAC1) { __HAL_RCC_DAC1_CLK_DISABLE(); }
}
/* USER CODE END 1 */
