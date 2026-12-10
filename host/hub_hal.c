/* hub_hal.c - see hub_hal.h and host/hub_host.py. */

#include "hub_hal.h"

void hub_write(hub_t *hub, uint8_t addr, uint8_t value)
{
    uint8_t out[2];
    uint8_t in[2] = { 0, 0 };

    out[0] = (uint8_t)(addr & 0x7F);
    out[1] = value;
    hub->transfer(hub->ctx, out, in, 2);
}

uint8_t hub_read(hub_t *hub, uint8_t addr)
{
    uint8_t out[2];
    uint8_t in[2] = { 0, 0 };

    out[0] = (uint8_t)(addr & 0x7F) | 0x80;
    out[1] = 0;
    hub->transfer(hub->ctx, out, in, 2);
    return in[1];
}

void hub_apply_route(hub_t *hub, const uint16_t *route, size_t count)
{
    size_t i;

    for (i = 0; i < count; i++) {
        uint16_t word = route[i];
        hub_write(hub, HUB_REG_RT_IDX, (uint8_t)i);
        hub_write(hub, HUB_REG_RT_SRC, (uint8_t)(word & 0x7F));
        hub_write(hub, HUB_REG_RT_FLAG, (uint8_t)((word >> 7) & 0x07));
    }
    hub_write(hub, HUB_REG_CTRL, HUB_CTRL_ENABLE | HUB_CTRL_COMMIT);
}

uint8_t hub_route_src(hub_t *hub, uint8_t index)
{
    hub_write(hub, HUB_REG_RT_RD_IDX, index);
    return hub_read(hub, HUB_REG_RT_RD_SRC);
}

uint8_t hub_route_flags(hub_t *hub, uint8_t index)
{
    hub_write(hub, HUB_REG_RT_RD_IDX, index);
    return hub_read(hub, HUB_REG_RT_RD_FLAG);
}

void hub_set_rails(hub_t *hub, uint8_t pwr_en, uint8_t pwr_sel, uint8_t slots)
{
    uint8_t slot;

    for (slot = 0; slot < slots; slot++) {
        uint8_t value = (uint8_t)((((pwr_sel >> slot) & 1) << 1) | ((pwr_en >> slot) & 1));
        hub_write(hub, HUB_REG_PWR_IDX, slot);
        hub_write(hub, HUB_REG_PWR_DAT, value);
    }
}

uint8_t hub_read_sense(hub_t *hub, uint8_t slot, uint8_t position)
{
    int i;

    hub_write(hub, HUB_REG_SENSE_SEL,
              (uint8_t)((slot & 0x0F) | ((position & 0x0F) << 4)));
    for (i = 0; i < 8; i++) {
        (void)hub_read(hub, HUB_REG_STATUS);   /* let the mux settle */
    }
    return (uint8_t)(hub_read(hub, HUB_REG_SENSE) & 1);
}

uint8_t hub_events(hub_t *hub)
{
    return hub_read(hub, HUB_REG_EVENT);
}

void hub_clear_events(hub_t *hub)
{
    hub_write(hub, HUB_REG_EVT_CLR, 0xFF);
}

uint8_t hub_spi_transfer(hub_t *hub, uint8_t fb_pin, uint8_t tx)
{
    uint8_t value;
    int tries;

    hub_write(hub, HUB_REG_ENG_FB, fb_pin);
    hub_write(hub, HUB_REG_SPI_CFG, 0x04);
    hub_write(hub, HUB_REG_SPI_TX, tx);
    hub_write(hub, HUB_REG_SPI_CMD, 0x02);   /* start */

    for (tries = 0; tries < 1000; tries++) {
        if (hub_read(hub, HUB_REG_SPI_STAT) & 0x01) {
            break;
        }
    }
    value = hub_read(hub, HUB_REG_SPI_RX);
    hub_write(hub, HUB_REG_SPI_CMD, 0x01);   /* pop */
    return value;
}

static int hub_i2c_wait(hub_t *hub);

int hub_i2c_scan(hub_t *hub, uint8_t fb_pin, uint8_t *found, size_t max)
{
    size_t count = 0;
    uint8_t address;

    hub_write(hub, HUB_REG_ENG_FB, fb_pin);
    hub_write(hub, HUB_REG_I2C_CFG, 8);
    for (address = 0x08; address <= 0x77; address++) {
        int stat;
        hub_write(hub, HUB_REG_I2C_DATA, (uint8_t)(address << 1));
        hub_write(hub, HUB_REG_I2C_CMD, 0x05);   /* start | write */
        stat = hub_i2c_wait(hub);
        if (stat == 0 && count < max) {
            found[count++] = address;
        }
    }
    hub_write(hub, HUB_REG_I2C_CMD, 0x02);       /* stop */
    return (int)count;
}

static int hub_i2c_wait(hub_t *hub)
{
    int tries;

    for (tries = 0; tries < 1000; tries++) {
        uint8_t stat = hub_read(hub, HUB_REG_I2C_STAT);
        if (stat & 0x01) {
            return (stat & 0x02) ? -1 : 0;   /* -1 on a nack */
        }
    }
    return -1;
}

uint8_t hub_i2c_read(hub_t *hub, uint8_t fb_pin, uint8_t address)
{
    uint8_t value;

    hub_write(hub, HUB_REG_ENG_FB, fb_pin);
    hub_write(hub, HUB_REG_I2C_CFG, 8);
    hub_write(hub, HUB_REG_I2C_DATA, (uint8_t)((address << 1) | 1));
    hub_write(hub, HUB_REG_I2C_CMD, 0x09);   /* start | read */
    if (hub_i2c_wait(hub) < 0) {
        return 0;
    }
    value = hub_read(hub, HUB_REG_I2C_DATA);
    hub_write(hub, HUB_REG_I2C_CMD, 0x02);   /* stop */
    return value;
}

int hub_i2c_write(hub_t *hub, uint8_t fb_pin, uint8_t address, uint8_t value)
{
    hub_write(hub, HUB_REG_ENG_FB, fb_pin);
    hub_write(hub, HUB_REG_I2C_CFG, 8);
    hub_write(hub, HUB_REG_I2C_DATA, (uint8_t)(address << 1));
    hub_write(hub, HUB_REG_I2C_CMD, 0x05);   /* start | write */
    if (hub_i2c_wait(hub) < 0) {
        return -1;
    }
    hub_write(hub, HUB_REG_I2C_DATA, value);
    hub_write(hub, HUB_REG_I2C_CMD, 0x04);   /* write the data byte */
    if (hub_i2c_wait(hub) < 0) {
        return -1;
    }
    hub_write(hub, HUB_REG_I2C_CMD, 0x02);   /* stop */
    return 0;
}
