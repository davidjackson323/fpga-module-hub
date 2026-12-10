// hub_ecp5.v - the carrier's top level for a Lattice ECP5.
//
// The port names here are what the constraint file refers to. The FPGA pins
// they end up on are in boards/hub_v1.json, and hubcfg verify --lpf checks
// them against a real nextpnr constraint file.
//
// Part: LFE5UM5G-25F-8BG256C (the 25k die in the 256 ball package: 197 user
// I/O, and the whole toolchain is open source).

`include "hub_nets.vh"

module hub_ecp5 (
    input  wire         clk_12mhz,
    input  wire         rst_n,

    // command port to the host MCU
    input  wire         spi_sck,
    input  wire         spi_mosi,
    input  wire         spi_cs_n,
    output wire         spi_miso,

    // host MCU lines
    input  wire [15:0]  mcu_out,
    output wire [15:0]  mcu_in,

    // module slots, one bidirectional line each
    inout  wire [`HUB_SLOTS*`HUB_SLOT_SIGNALS-1:0] slot_io,

    // one sense line and an address: the board muxes a socket's positions
    input  wire       slot_sense,
    input  wire [7:0] slot_sense_sel,

    // switched rails, one enable and one select per slot
    output wire [`HUB_SLOTS-1:0] pwr_en,
    output wire [`HUB_SLOTS-1:0] pwr_sel,

    // a few status LEDs: which slots have their rail switched on
    output wire [3:0]   led
);

  hub_top #(
      .SLOTS        (`HUB_SLOTS),
      .SLOT_SIGNALS (`HUB_SLOT_SIGNALS),
      .MCU_OUT      (`HUB_MCU_OUT),
      .MCU_IN       (`HUB_MCU_IN)
  ) dut (
      .clk      (clk_12mhz),
      .rst_n    (rst_n),
      .spi_sck  (spi_sck),
      .spi_mosi (spi_mosi),
      .spi_cs_n (spi_cs_n),
      .spi_miso (spi_miso),
      .mcu_out  (mcu_out),
      .mcu_in   (mcu_in),
      .slot_io  (slot_io),
      .slot_sense(slot_sense),
      .slot_sense_sel(slot_sense_sel),
      .slot_pu  (),
      .pwr_en   (pwr_en),
      .pwr_sel  (pwr_sel)
  );

  assign led = pwr_en[3:0];

endmodule
