# The command protocol

The MCU talks to the FPGA over a two wire SPI command port. The FPGA is the
slave.

## Frame

```
byte 1:  { read_flag, addr[6:0] }
byte 2:  data
```

- `read_flag` = 0: byte 2 is written to the register at `addr`.
- `read_flag` = 1: byte 2 is the value of the register at `addr`.

MSB first, SPI mode 0. The command port runs at **1 MHz or slower** - it
carries configuration, not data, and the read path needs a few system clocks
to settle.

A route table write is 96 entries x 3 frames; at 1 MHz that is about 5 ms,
which is fine for a configuration port and would be far too slow for a data
port. Use the SPI *engine* for module traffic, not this port.

## Register map

| addr | name | access | meaning |
|---|---|---|---|
| 0x00 | ID | r | 0x55 |
| 0x01 | VER | r | 0x01 |
| 0x02 | CTRL | rw | bit0 enable, bit1 commit |
| 0x03 | STATUS | r | bit0 route active, bit1 spi busy, bit2 i2c busy, bit3 uart busy, bit4 uart rx |
| 0x04 | PWR_IDX | w | slot index for the power registers |
| 0x05 | PWR_DAT | w | bit1 rail select (1 = 5 V), bit0 rail enable |
| 0x06 | PWR_RD | r | the committed power setting of the slot in PWR_IDX |
| 0x07 | EVENT | r | sticky change flags on the FPGA -> MCU lines |
| 0x08 | EVT_CLR | w | clear the event flags |
| 0x09 | RT_IDX | w | route table index to write |
| 0x0A | RT_SRC | w | source id for that destination |
| 0x0B | RT_FLAG | w | bit2 open drain, bit1 pull up, bit0 drive enable |
| 0x0C | ENG_FB | rw | the slot signal index the engines sample (MISO, SDA, RX) |
| 0x0D | SPI_CFG | rw | bits 7:6 mode, bits 5:0 half period divider |
| 0x0E | SPI_TX | w | push a byte to shift out |
| 0x0F | SPI_RX | r | the last byte received |
| 0x10 | SPI_STAT | r | bit0 rx valid, bit2 busy |
| 0x11 | SPI_CMD | w | bit0 rx pop, bit1 start |
| 0x12 | I2C_CFG | rw | quarter period divider |
| 0x13 | I2C_CMD | w | bit0 start, bit1 stop, bit2 write, bit3 read, bit4 nack |
| 0x14 | I2C_DATA | rw | the byte to send or the byte received |
| 0x15 | I2C_STAT | r | bit0 done (sticky), bit1 nack, bit2 busy |
| 0x16 | UART_CFG | rw | quarter period divider, low byte |
| 0x17 | UART_CFGH | rw | quarter period divider, high byte |
| 0x18 | UART_TX | w | push a byte |
| 0x19 | UART_RX | r | the last byte received |
| 0x1A | UART_STAT | r | bit0 rx valid, bits 4:2 rx count |
| 0x1B | UART_CMD | w | bit0 rx pop, bit1 tx start |
| 0x1C | RT_RD_IDX | w | route table index to read back |
| 0x1D | RT_RD_SRC | r | the source id the fabric is using |
| 0x1E | RT_RD_FLG | r | the flags the fabric is using |

## Writing a plan

```python
hub.write(RT_IDX, idx)
hub.write(RT_SRC, src_id & 0x7F)
hub.write(RT_FLAG, (od << 2) | (pull << 1) | enable)
...
hub.write(CTRL, CTRL_ENABLE | CTRL_COMMIT)
```

Everything the fabric is running lives in a shadow bank. `COMMIT` copies the
shadow into the active bank in one clock, so a module never sees half a
table.

Read the live table back with RT_RD_IDX / RT_RD_SRC / RT_RD_FLG. The host
should do this after every commit: it is the difference between "the plan was
sent" and "the plan is in the fabric".

## The engines

### SPI

```python
hub.write(ENG_FB, miso_pin)      # the MISO pin of this device
hub.write(SPI_CFG, 0x04)         # half period = 4 clocks
hub.write(SPI_TX, byte)
hub.write(SPI_CMD, SPI_CMD_START)
while not (hub.read(SPI_STAT) & 0x01):
    pass
value = hub.read(SPI_RX)
hub.write(SPI_CMD, SPI_CMD_RX_POP)
```

Mode 0, MSB first. The chip select follows ENG_FB: the engine asserts the CS
of the slot that owns the MISO pin.

### I2C

```python
hub.write(ENG_FB, sda_pin)
hub.write(I2C_CFG, 8)
hub.write(I2C_DATA, address << 1)
hub.write(I2C_CMD, I2C_CMD_START | I2C_CMD_WRITE)
while not (hub.read(I2C_STAT) & 0x01):
    pass
if hub.read(I2C_STAT) & 0x02:
    raise Nack()
```

The done and nack flags are sticky until the next transaction, so a host that
polls slowly will not miss them.

### UART

The receiver samples ENG_FB at four times the baud rate and frames the
bytes. Divider = clock / (4 x baud); at 12 MHz, 9600 baud is 312.

## Timing

| thing | value |
|---|---|
| system clock | 12 MHz |
| command port | 1 MHz or slower |
| SPI engine | half period divider, 0 means 1 clock |
| I2C engine | quarter period divider; 100 kHz at 12 MHz is 30 |
| UART engine | divider = clock / (4 x baud) |

## Reference driver

`host/hub_host.py` implements all of the above in Python, over any transport
that can shift bytes (`transfer()` - spidev, for instance). It also carries
a `SimTransport` that models the register file in software, so the host
driver can be tested without hardware.
