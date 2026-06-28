/**
  ******************************************************************************
  * @file    protocol.c
  * @brief   串口协议实现：接收文本命令、解析执行、发送 OK/ERR 响应、
  *          打包并发送二进制波形帧。UART TX 使用 DMA，不阻塞主循环。
  ******************************************************************************
  */
#include "protocol.h"
#include "usart.h"
#include "scope.h"
#include "signal_gen.h"
#include "app.h"
#include <string.h>
#include <stdlib.h>

#define PROTO_RX_BUF_SIZE   128U
#define PROTO_TX_BUF_SIZE   1100U

/* 接收缓冲区与状态 */
static uint8_t rx_buf[PROTO_RX_BUF_SIZE];
static uint16_t rx_len = 0;
static volatile uint8_t line_ready = 0;

/* 发送缓冲区与状态 */
static uint8_t tx_buf[PROTO_TX_BUF_SIZE];
static volatile uint8_t tx_busy = 0;

/* 帧序号 */
static uint16_t frame_seq = 0;

/* 协议状态 */
typedef enum {
  PROTO_IDLE = 0,
  PROTO_LINE_READY,
  PROTO_TX_BUSY_STATE
} proto_state_t;

static proto_state_t proto_state = PROTO_IDLE;

extern UART_HandleTypeDef huart1;
extern DMA_HandleTypeDef hdma_usart1_tx;

/* ---- UART 逐字节接收 ---- */

static volatile uint8_t uart1_rx_byte;

void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
  if (huart->Instance == USART1) {
    protocol_on_rx_byte(uart1_rx_byte);
    HAL_UART_Receive_IT(&huart1, (uint8_t*)&uart1_rx_byte, 1);
  }
}

/* 中断中逐字节接收（由 USART1_IRQHandler 调用） */
void protocol_on_rx_byte(uint8_t byte)
{
  if (line_ready) return;  /* 上一行未处理，丢弃 */

  if (byte == '\n' || byte == '\r') {
    if (rx_len > 0) {
      rx_buf[rx_len] = '\0';
      line_ready = 1;
    }
  } else {
    if (rx_len < (PROTO_RX_BUF_SIZE - 1U)) {
      rx_buf[rx_len++] = byte;
    } else {
      rx_len = 0;  /* 溢出丢弃 */
    }
  }
}

/* UART TX 完成回调 */
void protocol_on_tx_complete(void)
{
  tx_busy = 0;
  if (proto_state == PROTO_TX_BUSY_STATE) {
    proto_state = PROTO_IDLE;
  }
}

void HAL_UART_TxCpltCallback(UART_HandleTypeDef *huart)
{
  if (huart->Instance == USART1) {
    protocol_on_tx_complete();
  }
}

/* ---- 发送辅助 ---- */

static void proto_send_bytes(const uint8_t *data, uint16_t len)
{
  HAL_UART_Transmit(&huart1, (uint8_t*)data, len, HAL_MAX_DELAY);
}

void protocol_send_ok(void)
{
  const char *ok = "OK\n";
  proto_send_bytes((const uint8_t*)ok, 3);
}

void protocol_send_err(const char *code)
{
  uint16_t len = 4 + (uint16_t)strlen(code) + 1;  /* "ERR " + code + "\n" */
  if (len > 64U) len = 64U;
  uint8_t tmp[64];
  tmp[0] = 'E'; tmp[1] = 'R'; tmp[2] = 'R'; tmp[3] = ' ';
  uint16_t i;
  for (i = 0; i < len - 5 && code[i]; i++) { tmp[4+i] = (uint8_t)code[i]; }
  tmp[4+i] = '\n';
  proto_send_bytes(tmp, 4+i+1);
}

/* ---- 二进制波形帧打包与发送 ---- */

/* 简单累加校验（小端序） */
static uint16_t calc_checksum(const uint8_t *data, uint16_t len)
{
  uint32_t sum = 0;
  for (uint16_t i = 0; i < len; i++) { sum += data[i]; }
  return (uint16_t)(sum & 0xFFFFU);
}

int protocol_send_scope_frame(void)
{
  if (tx_busy) return -1;  /* UART 忙，丢弃本帧 */

  const uint16_t points = scope_get_frame_points();
  const uint16_t payload_len = points * 2U;  /* 每点 uint16_t */
  const uint16_t header_len = 17U;           /* magic(2)+ver(1)+type(1)+seq(2)+flags(2)+rate(4)+points(2)+trig_idx(2)+plen(2) */
  const uint16_t total_len = header_len + payload_len + 2U;  /* +checksum(2) */

  if (total_len > PROTO_TX_BUF_SIZE) return -1;

  uint16_t idx = 0;

  /* Header */
  tx_buf[idx++] = PROTO_MAGIC_0;
  tx_buf[idx++] = PROTO_MAGIC_1;
  tx_buf[idx++] = PROTO_VERSION;
  tx_buf[idx++] = PROTO_TYPE_WAVE;

  /* seq (小端) */
  tx_buf[idx++] = (uint8_t)(frame_seq & 0xFF);
  tx_buf[idx++] = (uint8_t)(frame_seq >> 8);
  frame_seq++;

  /* flags (小端) */
  uint16_t flags = scope_get_flags();
  tx_buf[idx++] = (uint8_t)(flags & 0xFF);
  tx_buf[idx++] = (uint8_t)(flags >> 8);

  /* sample_rate (小端, 4字节) */
  uint32_t rate = scope_cfg.sample_rate_hz;
  tx_buf[idx++] = (uint8_t)(rate & 0xFF);
  tx_buf[idx++] = (uint8_t)((rate >> 8) & 0xFF);
  tx_buf[idx++] = (uint8_t)((rate >> 16) & 0xFF);
  tx_buf[idx++] = (uint8_t)((rate >> 24) & 0xFF);

  /* points (小端) */
  tx_buf[idx++] = (uint8_t)(points & 0xFF);
  tx_buf[idx++] = (uint8_t)(points >> 8);

  /* trigger_index (小端) */
  uint16_t trig = scope_get_trigger_index();
  tx_buf[idx++] = (uint8_t)(trig & 0xFF);
  tx_buf[idx++] = (uint8_t)(trig >> 8);

  /* payload_len (小端) */
  tx_buf[idx++] = (uint8_t)(payload_len & 0xFF);
  tx_buf[idx++] = (uint8_t)(payload_len >> 8);

  /* Payload: ADC 原始数据（小端序，STM32 本身就是小端） */
  const uint16_t *frame_data = scope_get_frame_data();
  memcpy(&tx_buf[idx], frame_data, payload_len);
  idx += payload_len;

  /* Checksum (小端) */
  uint16_t cksum = calc_checksum(tx_buf, idx);
  tx_buf[idx++] = (uint8_t)(cksum & 0xFF);
  tx_buf[idx++] = (uint8_t)(cksum >> 8);

  proto_send_bytes(tx_buf, idx);
  return 0;
}

/* ---- 命令解析 ---- */

static int parse_int(const char *s, long *out)
{
  char *end;
  long v = strtol(s, &end, 10);
  if (end == s) return -1;
  *out = v;
  return 0;
}

static int parse_float_x1000(const char *s, long *out_mv)
{
  char *end;
  float v = strtof(s, &end);
  if (end == s) return -1;
  *out_mv = (long)(v * 1000.0f);
  return 0;
}

static void handle_command(void)
{
  char *cmd = (char*)rx_buf;
  char *saveptr = NULL;
  char *token;

  token = strtok_r(cmd, " \t", &saveptr);
  if (!token) { protocol_send_err("BAD_PARAM"); return; }

  /* PING */
  if (strcmp(token, "PING") == 0) {
    protocol_send_ok();
  }
  /* SCOPE 命令族 */
  else if (strcmp(token, "SCOPE") == 0) {
    token = strtok_r(NULL, " \t", &saveptr);
    if (!token) { protocol_send_err("BAD_PARAM"); return; }

    if (strcmp(token, "START") == 0) {
      app_request_scope_start();
      protocol_send_ok();
    }
    else if (strcmp(token, "STOP") == 0) {
      app_request_scope_stop();
      protocol_send_ok();
    }
    else if (strcmp(token, "RATE") == 0) {
      token = strtok_r(NULL, " \t", &saveptr);
      if (!token) { protocol_send_err("BAD_PARAM"); return; }
      long rate;
      if (parse_int(token, &rate) != 0 || rate <= 0) { protocol_send_err("BAD_PARAM"); return; }
      scope_set_sample_rate((uint32_t)rate);
      protocol_send_ok();
    }
    else if (strcmp(token, "TRIG") == 0) {
      token = strtok_r(NULL, " \t", &saveptr);
      if (!token) { protocol_send_err("BAD_PARAM"); return; }

      scope_trigger_mode_t mode;
      if (strcmp(token, "AUTO") == 0)       mode = SCOPE_TRIGGER_AUTO;
      else if (strcmp(token, "NORMAL") == 0) mode = SCOPE_TRIGGER_NORMAL;
      else if (strcmp(token, "SINGLE") == 0) mode = SCOPE_TRIGGER_SINGLE;
      else { protocol_send_err("BAD_PARAM"); return; }

      /* 触发电平（电压值，如 1.65） */
      token = strtok_r(NULL, " \t", &saveptr);
      if (!token) { protocol_send_err("BAD_PARAM"); return; }
      long level_mv;
      if (parse_float_x1000(token, &level_mv) != 0) { protocol_send_err("BAD_PARAM"); return; }
      /* 电压 -> ADC 阈值: adc = V * 4095 / 3.3 */
      uint16_t level_adc = (uint16_t)((level_mv * 4095UL) / 3300UL);
      scope_set_trigger(mode, level_adc);
      protocol_send_ok();
    }
    else {
      protocol_send_err("UNSUPPORTED");
    }
  }
  /* GEN 命令族 */
  else if (strcmp(token, "GEN") == 0) {
    token = strtok_r(NULL, " \t", &saveptr);
    if (!token) { protocol_send_err("BAD_PARAM"); return; }

    if (strcmp(token, "STOP") == 0) {
      siggen_stop();
      protocol_send_ok();
    }
    else {
      /* GEN <WAVE> <FREQ> <VPP> */
      siggen_wave_t wave;
      if (strcmp(token, "SINE") == 0)         wave = SIGGEN_WAVE_SINE;
      else if (strcmp(token, "SQUARE") == 0)   wave = SIGGEN_WAVE_SQUARE;
      else if (strcmp(token, "TRIANGLE") == 0) wave = SIGGEN_WAVE_TRIANGLE;
      else { protocol_send_err("UNSUPPORTED"); return; }

      token = strtok_r(NULL, " \t", &saveptr);
      if (!token) { protocol_send_err("BAD_PARAM"); return; }
      long freq;
      if (parse_int(token, &freq) != 0 || freq <= 0) { protocol_send_err("BAD_PARAM"); return; }

      token = strtok_r(NULL, " \t", &saveptr);
      if (!token) { protocol_send_err("BAD_PARAM"); return; }
      long vpp_mv;
      if (parse_float_x1000(token, &vpp_mv) != 0 || vpp_mv <= 0) { protocol_send_err("BAD_PARAM"); return; }

      /* 默认偏置 1.65V = 1650mV */
      int ret = siggen_configure(wave, (uint32_t)freq, (uint16_t)vpp_mv, 1650U);
      if (ret != 0) { protocol_send_err("BAD_PARAM"); return; }

      siggen_start();
      protocol_send_ok();
    }
  }
  else {
    protocol_send_err("UNSUPPORTED");
  }
}

/* ---- 主循环处理 ---- */

void protocol_init(void)
{
  rx_len = 0;
  line_ready = 0;
  tx_busy = 0;
  frame_seq = 0;
  proto_state = PROTO_IDLE;

  /* 启动 UART 逐字节中断接收 */
  HAL_UART_Receive_IT(&huart1, (uint8_t*)&uart1_rx_byte, 1);
}

void protocol_process(void)
{
  /* 处理已接收的命令行 */
  if (line_ready) {
    handle_command();
    rx_len = 0;
    line_ready = 0;
  }

  /* 如果示波器帧就绪且 UART 空闲，发送波形帧 */
  if (scope_frame_ready() && !tx_busy) {
    if (protocol_send_scope_frame() == 0) {
      scope_clear_frame_ready();
    } else {
      scope_cfg.flags |= PROTO_FLAG_UART_BUSY;
    }
  }
}