/* hub_hal.h - the MCU's side of the hub's command port.
 *
 * The FPGA is the slave: a frame is two bytes, {read_flag, addr[6:0]} then
 * the data byte. The transport is whatever the MCU has - SPI, usually, but
 * anything that can shift bytes out and in will do.
 *
 * The C port of the Python reference driver in host/hub_host.py.
 */

#ifndef HUB_HAL_H
#define HUB_HAL_H

#include <stdint.h>
#include <stddef.h>

/* register addresses, matching rtl/hub_top.v */
#define HUB_REG_ID          0x00
#define HUB_REG_VER         0x01
#define HUB_REG_CTRL        0x02
#define HUB_REG_STATUS      0x03
#define HUB_REG_PWR_IDX     0x04
#define HUB_REG_PWR_DAT     0x05
#define HUB_REG_PWR_RD      0x06
#define HUB_REG_EVENT       0x07
#define HUB_REG_EVT_CLR     0x08
#define HUB_REG_RT_IDX      0x09
#define HUB_REG_RT_SRC      0x0A
#define HUB_REG_RT_FLAG     0x0B
#define HUB_REG_ENG_FB      0x0C
#define HUB_REG_SPI_CFG     0x0D
#define HUB_REG_SPI_TX      0x0E
#define HUB_REG_SPI_RX      0x0F
#define HUB_REG_SPI_STAT    0x10
#define HUB_REG_SPI_CMD     0x11
#define HUB_REG_I2C_CFG     0x12
#define HUB_REG_I2C_CMD     0x13
#define HUB_REG_I2C_DATA    0x14
#define HUB_REG_I2C_STAT    0x15
#define HUB_REG_UART_CFG    0x16
#define HUB_REG_UART_CFGH   0x17
#define HUB_REG_UART_TX     0x18
#define HUB_REG_UART_RX     0x19
#define HUB_REG_UART_STAT   0x1A
#define HUB_REG_UART_CMD    0x1B
#define HUB_REG_RT_RD_IDX   0x1C
#define HUB_REG_RT_RD_SRC   0x1D
#define HUB_REG_RT_RD_FLAG  0x1E
#define HUB_REG_SENSE       0x1F
#define HUB_REG_SENSE_SEL   0x20
#define HUB_REG_SENSE_SEL_W 0x21

#define HUB_CTRL_ENABLE     0x01
#define HUB_CTRL_COMMIT     0x02

/* route word: src[6:0], enable, pull-up, open-drain */
#define HUB_ROUTE_WORD(src, en, pull, od) \
    ((uint16_t)((src) & 0x7F) | ((en) ? 0x0080 : 0) | \
     ((pull) ? 0x0100 : 0) | ((od) ? 0x0200 : 0))

/* the transport: shift two bytes out, shift two bytes in */
typedef int (*hub_transfer_fn)(void *ctx, const uint8_t *out, uint8_t *in, size_t len);

typedef struct {
    hub_transfer_fn transfer;
    void *ctx;
} hub_t;

void hub_write(hub_t *hub, uint8_t addr, uint8_t value);
uint8_t hub_read(hub_t *hub, uint8_t addr);

/* push a compiled route table into the fabric and commit it */
void hub_apply_route(hub_t *hub, const uint16_t *route, size_t count);

/* read the live table back out of the fabric */
uint8_t hub_route_src(hub_t *hub, uint8_t index);
uint8_t hub_route_flags(hub_t *hub, uint8_t index);

/* the switched rails: bit n of en switches slot n on, bit n of sel picks 5 V */
void hub_set_rails(hub_t *hub, uint8_t pwr_en, uint8_t pwr_sel, uint8_t slots);

/* what one position of one socket reads */
uint8_t hub_read_sense(hub_t *hub, uint8_t slot, uint8_t position);

/* what one position of one socket reads */
uint8_t hub_read_sense(hub_t *hub, uint8_t slot, uint8_t position);

uint8_t hub_events(hub_t *hub);
void hub_clear_events(hub_t *hub);

/* one SPI byte to a module; the chip select follows the feedback pin */
uint8_t hub_spi_transfer(hub_t *hub, uint8_t fb_pin, uint8_t tx);
uint8_t hub_i2c_read(hub_t *hub, uint8_t fb_pin, uint8_t address);
int hub_i2c_write(hub_t *hub, uint8_t fb_pin, uint8_t address, uint8_t value);

/* find out what is on the bus: returns how many addresses answered */
int hub_i2c_scan(hub_t *hub, uint8_t fb_pin, uint8_t *found, size_t max);

#endif /* HUB_HAL_H */
