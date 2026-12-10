// hub_top.v - the module hub.
//
//   MCU  <--SPI-->  FPGA  <--crossbar-->  module slots
//
// The FPGA owns the wiring. The host (or the AI standing in for it) writes a
// route table into the fabric; the fabric then connects whatever the plan
// says, and reports back what the modules are doing.
//
// Register map (SPI frames are two bytes: {rd,addr[6:0]} then data):
//   00 ID       r  0x55            0C ENG_FB   rw  feedback pin (slot signal index)
//   01 VER      r  0x01            0D SPI_CFG  rw  {mode[1:0], div[5:0]}
//   02 CTRL     rw {en, commit}    0E SPI_TX   w   push a byte
//   03 STATUS   r                  0F SPI_RX   r   last byte received
//   04 PWR_IDX  w  slot index      10 SPI_STAT r
//   05 PWR_DAT  w  {sel, en}       11 SPI_CMD  w   {rx_pop, start}
//   06 PWR_RD   r  {sel, en}       12 I2C_CFG  rw  quarter period
//   07 EVENT    r  sticky          13 I2C_CMD  w
//   08 EVT_CLR  w                  14 I2C_DATA rw
//   09 RT_IDX   w  route index     15 I2C_STAT r
//   0A RT_SRC   w  source id       16/17 UART_CFG rw  18 UART_TX w
//   0B RT_FLAG  w  {od,pull,en}    19 UART_RX r  1A UART_STAT r  1B UART_CMD w
//                                   1C RT_RD_IDX w  1D RT_RD_SRC r  1E RT_RD_FLG r
//
// The power rails are per slot and are committed with the route table, so a
// module never sees a rail change without its wiring changing at the same
// moment.

`include "hub_nets.vh"

module hub_top #(
    parameter SLOTS        = `HUB_SLOTS,
    parameter SLOT_SIGNALS = `HUB_SLOT_SIGNALS,
    parameter MCU_OUT      = `HUB_MCU_OUT,
    parameter MCU_IN       = `HUB_MCU_IN,
    parameter NDEST        = `HUB_DEST_COUNT,
    parameter NSRC         = `HUB_SRC_COUNT
) (
    input  wire clk,
    input  wire rst_n,

    // SPI command port (the FPGA is the slave)
    input  wire spi_sck,
    input  wire spi_mosi,
    input  wire spi_cs_n,
    output wire spi_miso,

    // MCU <-> FPGA lines
    input  wire [MCU_OUT-1:0] mcu_out,
    output wire [MCU_IN-1:0]  mcu_in,

    // module side of the slot level shifters. One bidirectional pin per
    // signal: the shifter is auto-directioning, so the FPGA drives the line
    // when the plan says so and reads it when the module does.
    inout  wire [SLOTS*SLOT_SIGNALS-1:0] slot_io,

    // What one position of one slot reads. The board muxes a socket's ten
    // positions onto this line and the FPGA picks which one with
    // slot_sense_sel, so the hub can look at any pin of any socket.
    input  wire       slot_sense,
    input  wire [7:0] slot_sense_sel,
    output wire [SLOTS*SLOT_SIGNALS-1:0] slot_pu,

    // switched power rails, one enable and one select per slot
    output wire [SLOTS-1:0] pwr_en,
    output wire [SLOTS-1:0] pwr_sel
);

  // ---- command port ------------------------------------------------
  wire [6:0] reg_addr;
  wire [7:0] reg_wdata;
  wire       reg_we;
  wire       reg_rd;
  reg  [7:0] reg_rdata;

  cmd_spi u_cmd (
      .clk      (clk),
      .rst_n    (rst_n),
      .sck      (spi_sck),
      .mosi     (spi_mosi),
      .cs_n     (spi_cs_n),
      .miso     (spi_miso),
      .reg_addr (reg_addr),
      .reg_wdata(reg_wdata),
      .reg_we   (reg_we),
      .reg_rd   (reg_rd),
      .reg_rdata(reg_rdata)
  );

  // ---- registers ----------------------------------------------------
  reg [7:0] r_ctrl;
  reg [6:0] r_pwr_idx;
  reg [7:0] r_pwr_dat;
  reg [6:0] r_rt_idx;
  reg [7:0] r_rt_src;
  reg [7:0] r_rt_flag;
  reg [6:0] r_rt_rdidx;
  reg [7:0] r_eng_fb;
  reg [7:0] r_spi_cfg;
  reg [7:0] r_spi_tx;
  reg [7:0] r_spi_cmd;
  reg [7:0] r_i2c_cfg;
  reg [7:0] r_i2c_cmd;
  reg [7:0] r_i2c_data;
  reg [7:0] r_uart_cfg;
  reg [7:0] r_uartcfgh;
  reg [7:0] r_uart_tx;
  reg [7:0] r_uart_cmd;
  reg [7:0] r_evtclr;
  reg       r_sense;
  reg [7:0] r_sense_sel;
  reg       sense_meta, sense_sync;

  reg [7:0]  r_event;
  reg        route_active;
  reg        commit_pulse;

  // per slot power settings, shadow and committed
  reg [1:0] pwr_shadow [0:SLOTS-1];
  reg [1:0] pwr_active [0:SLOTS-1];

  integer i;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      r_ctrl      <= 8'h00;
      r_pwr_idx   <= 7'h00;
      r_pwr_dat   <= 8'h00;
      r_rt_idx    <= 7'h00;
      r_rt_src    <= 8'h00;
      r_rt_flag   <= 8'h00;
      r_rt_rdidx  <= 7'h00;
      r_eng_fb    <= 8'h00;
      r_spi_cfg   <= 8'h00;
      r_spi_tx    <= 8'h00;
      r_spi_cmd   <= 8'h00;
      r_i2c_cfg   <= 8'h00;
      r_i2c_cmd   <= 8'h00;
      r_i2c_data  <= 8'h00;
      r_uart_cfg  <= 8'h00;
      r_uartcfgh  <= 8'h00;
      r_uart_tx   <= 8'h00;
      r_uart_cmd  <= 8'h00;
      r_evtclr    <= 8'h00;
      r_sense     <= 1'b0;
      r_sense_sel <= 8'h00;
      sense_meta  <= 1'b0;
      sense_sync  <= 1'b0;
      route_active <= 1'b0;
    end else begin
      r_evtclr    <= 8'h00;
      r_spi_cmd   <= 8'h00;
      r_i2c_cmd   <= 8'h00;
      r_uart_cmd  <= 8'h00;
      commit_pulse <= 1'b0;

      if (reg_we) begin
        case (reg_addr)
          7'h02: begin
            r_ctrl <= reg_wdata;
            if (reg_wdata[1]) begin
              commit_pulse <= 1'b1;
              route_active  <= 1'b1;
            end
          end
          7'h04: r_pwr_idx   <= reg_wdata[6:0];
          7'h05: r_pwr_dat   <= reg_wdata;
          7'h08: r_evtclr    <= reg_wdata;
          7'h09: r_rt_idx    <= reg_wdata[6:0];
          7'h0A: r_rt_src    <= reg_wdata;
          7'h0B: r_rt_flag   <= reg_wdata;
          7'h0C: r_eng_fb    <= reg_wdata;
          7'h0D: r_spi_cfg   <= reg_wdata;
          7'h0E: r_spi_tx    <= reg_wdata;
          7'h11: r_spi_cmd   <= reg_wdata;
          7'h12: r_i2c_cfg   <= reg_wdata;
          7'h13: r_i2c_cmd   <= reg_wdata;
          7'h14: r_i2c_data  <= reg_wdata;
          7'h16: r_uart_cfg  <= reg_wdata;
          7'h17: r_uartcfgh  <= reg_wdata;
          7'h18: r_uart_tx   <= reg_wdata;
          7'h1B: r_uart_cmd  <= reg_wdata;
          7'h1C: r_rt_rdidx  <= reg_wdata[6:0];
          7'h21: r_sense_sel <= reg_wdata;
          default: ;
        endcase
      end

    end
  end

  // power settings live in their own file, committed with the route table
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (i = 0; i < SLOTS; i = i + 1) begin
        pwr_shadow[i] <= 2'b00;
        pwr_active[i] <= 2'b00;
      end
    end else begin
      if (reg_we && (reg_addr == 7'h05)) pwr_shadow[r_pwr_idx] <= r_pwr_dat[1:0];
      if (commit_pulse) begin
        for (i = 0; i < SLOTS; i = i + 1) pwr_active[i] <= pwr_shadow[i];
      end
    end
  end

  // ---- what the slot power pins actually read -------------------------
  // The sense lines are asynchronous to the system clock, so they are
  // synchronised before anybody looks at them.
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sense_meta <= 1'b0;
      sense_sync <= 1'b0;
    end else begin
      sense_meta <= slot_sense;
      sense_sync <= sense_meta;
    end
  end

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) r_sense <= 1'b0;
    else        r_sense <= sense_sync;
  end

  // ---- change detection on the FPGA -> MCU lines ---------------------
  reg [MCU_IN-1:0] mcu_in_d;
  reg [MCU_IN-1:0] mcu_in_dd;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      mcu_in_d  <= {MCU_IN{1'b0}};
      mcu_in_dd <= {MCU_IN{1'b0}};
    end else begin
      mcu_in_d  <= mcu_in;
      mcu_in_dd <= mcu_in_d;
    end
  end

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      r_event <= 8'h00;
    end else begin
      if (|mcu_in_dd) r_event <= r_event | (mcu_in_d ^ mcu_in_dd);
      if (r_evtclr != 8'h00) r_event <= r_event & ~r_evtclr;
    end
  end

  // ---- route table and crossbar -------------------------------------
  wire [NDEST*7-1:0] dest_src;
  wire [NDEST-1:0]   dest_en;
  wire [NDEST-1:0]   dest_pull;
  wire [NDEST-1:0]   dest_od;
  wire [NDEST-1:0]   dest_val;
  wire [6:0] rt_rd_src;
  wire [2:0] rt_rd_flag;

  route_table #(.NDEST(NDEST)) u_rt (
      .clk       (clk),
      .rst_n     (rst_n),
      .we_src    (reg_we && (reg_addr == 7'h0A)),
      .we_flag   (reg_we && (reg_addr == 7'h0B)),
      .waddr     (r_rt_idx),
      .wdata_src (reg_wdata[6:0]),
      .wdata_flag(reg_wdata[2:0]),
      .commit    (commit_pulse),
      .rdaddr    (r_rt_rdidx),
      .rd_src    (rt_rd_src),
      .rd_flag   (rt_rd_flag),
      .dest_src  (dest_src),
      .dest_en   (dest_en),
      .dest_pull (dest_pull),
      .dest_od   (dest_od)
  );

  // ---- engines -------------------------------------------------------
  // what the modules are driving, sampled and synchronised
  reg [SLOTS*SLOT_SIGNALS-1:0] slot_sync0, slot_sync1;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      slot_sync0 <= {SLOTS*SLOT_SIGNALS{1'b0}};
      slot_sync1 <= {SLOTS*SLOT_SIGNALS{1'b0}};
    end else begin
      slot_sync0 <= slot_io;
      slot_sync1 <= slot_sync0;
    end
  end

  wire [6:0] fb_pin  = r_eng_fb[6:0];
  wire       fb_val  = slot_sync1[fb_pin];
  wire [3:0] fb_slot = fb_pin[6:3];

  wire       spi_sck_o, spi_mosi_o, spi_cs_o, spi_rx_valid, spi_busy;
  wire [7:0] spi_rx_data;
  wire       i2c_sda, i2c_scl, i2c_done, i2c_nak, i2c_busy;
  wire [7:0] i2c_rx_data;
  wire       uart_tx_o, uart_tx_busy, uart_rx_valid;
  wire [7:0] uart_rx_data;
  wire [4:0] uart_rx_count;

  spi_master u_spi (
      .clk       (clk),
      .rst_n     (rst_n),
      .div       (r_spi_cfg[5:0]),
      .start     (r_spi_cmd[1]),
      .tx_data   (r_spi_tx),
      .rx_sampled(fb_val),
      .rx_pop    (r_spi_cmd[0]),
      .cs_sel    (1'b1),
      .sck       (spi_sck_o),
      .mosi      (spi_mosi_o),
      .cs_active (spi_cs_o),
      .rx_data   (spi_rx_data),
      .rx_valid  (spi_rx_valid),
      .busy      (spi_busy)
  );

  i2c_master u_i2c (
      .clk       (clk),
      .rst_n     (rst_n),
      .div       (r_i2c_cfg),
      .cmd_start (r_i2c_cmd[0]),
      .cmd_stop  (r_i2c_cmd[1]),
      .cmd_write (r_i2c_cmd[2]),
      .cmd_read  (r_i2c_cmd[3]),
      .cmd_nack  (r_i2c_cmd[4]),
      .tx_data   (r_i2c_data),
      .rx_sampled(fb_val),
      .sda       (i2c_sda),
      .scl       (i2c_scl),
      .rx_data   (i2c_rx_data),
      .done      (i2c_done),
      .nak       (i2c_nak),
      .busy      (i2c_busy)
  );

  uart_engine u_uart (
      .clk      (clk),
      .rst_n    (rst_n),
      .div      ({r_uartcfgh, r_uart_cfg}),
      .tx_data  (r_uart_tx),
      .tx_start (r_uart_cmd[1]),
      .rx_in    (fb_val),
      .rx_pop   (r_uart_cmd[0]),
      .tx_o     (uart_tx_o),
      .tx_busy  (uart_tx_busy),
      .rx_data  (uart_rx_data),
      .rx_valid (uart_rx_valid),
      .rx_count (uart_rx_count)
  );

  // ---- crossbar sources ---------------------------------------------
  wire [NSRC-1:0] src_val;

  assign src_val[`HUB_SRC_NONE]     = 1'b0;   // nothing drives anything
  assign src_val[`HUB_SRC_I2C_SDA]  = i2c_sda;
  assign src_val[`HUB_SRC_I2C_SCL]  = i2c_scl;
  assign src_val[`HUB_SRC_SPI_SCK]  = spi_sck_o;
  assign src_val[`HUB_SRC_SPI_MOSI] = spi_mosi_o;
  assign src_val[`HUB_SRC_UART_TX]  = uart_tx_o;

  genvar gi;
  generate
    for (gi = 0; gi < SLOTS; gi = gi + 1) begin : g_cs
      assign src_val[`HUB_SRC_SPI_CS0 + gi] = spi_cs_o & (fb_slot == gi[3:0]);
    end
    for (gi = 0; gi < MCU_OUT; gi = gi + 1) begin : g_mcuout
      assign src_val[`HUB_SRC_MCU_OUT0 + gi] = mcu_out[gi];
    end
    for (gi = 0; gi < SLOTS*SLOT_SIGNALS; gi = gi + 1) begin : g_slin
      assign src_val[`HUB_SRC_SLOT_IN0 + gi] = slot_sync1[gi];
    end
  endgenerate

  crossbar #(.NSRC(NSRC), .NDEST(NDEST)) u_xbar (
      .src_val (src_val),
      .dest_src(dest_src),
      .dest_en (dest_en),
      .dest_val(dest_val)
  );

  // ---- outputs -------------------------------------------------------
  // route_active is one bit wide: replicate it across the mask, otherwise
  // the bitwise and zero extends it and every destination but the first goes
  // dead
  wire [NDEST-1:0] act_mask = {NDEST{route_active}};
  wire [NDEST-1:0] oe_eff = dest_en & act_mask & ((~dest_od) | (~dest_val));

  generate
    for (gi = 0; gi < SLOTS*SLOT_SIGNALS; gi = gi + 1) begin : g_slot
      // the FPGA drives the line only when the plan says so; an open drain
      // line drives low or releases, never high
      assign slot_io[gi] = oe_eff[gi] ? (dest_od[gi] ? 1'b0 : dest_val[gi]) : 1'bz;
      assign slot_pu[gi] = dest_pull[gi];
    end
    for (gi = 0; gi < MCU_IN; gi = gi + 1) begin : g_mcuin
      assign mcu_in[gi] = dest_val[`HUB_DEST_MCU_IN0 + gi];
    end
    for (gi = 0; gi < SLOTS; gi = gi + 1) begin : g_pwr
      assign pwr_en[gi]  = pwr_active[gi][0];
      assign pwr_sel[gi] = pwr_active[gi][1];
    end
  endgenerate

  // ---- register readback ---------------------------------------------
  always @(*) begin
    case (reg_addr)
      7'h00: reg_rdata = 8'h55;
      7'h01: reg_rdata = 8'h01;
      7'h02: reg_rdata = r_ctrl;
      7'h03: reg_rdata = {2'b00, uart_rx_valid, uart_tx_busy, i2c_busy,
                          spi_busy, route_active, r_ctrl[0]};
      7'h04: reg_rdata = {1'b0, r_pwr_idx};
      7'h05: reg_rdata = r_pwr_dat;
      7'h06: reg_rdata = {6'b0, pwr_active[r_pwr_idx]};
      7'h07: reg_rdata = r_event;
      7'h09: reg_rdata = {1'b0, r_rt_idx};
      7'h0A: reg_rdata = r_rt_src;
      7'h0B: reg_rdata = r_rt_flag;
      7'h0C: reg_rdata = r_eng_fb;
      7'h0D: reg_rdata = r_spi_cfg;
      7'h0F: reg_rdata = spi_rx_data;
      7'h10: reg_rdata = {5'b0, spi_busy, 1'b0, spi_rx_valid};
      7'h12: reg_rdata = r_i2c_cfg;
      7'h14: reg_rdata = r_i2c_data;
      7'h15: reg_rdata = {5'b0, i2c_busy, i2c_nak, i2c_done};
      7'h16: reg_rdata = r_uart_cfg;
      7'h17: reg_rdata = r_uartcfgh;
      7'h19: reg_rdata = uart_rx_data;
      7'h1A: reg_rdata = {2'b0, uart_rx_count, 3'b0, uart_rx_valid};
      7'h1D: reg_rdata = {1'b0, rt_rd_src};
      7'h1F: reg_rdata = {7'd0, r_sense};
      7'h20: reg_rdata = r_sense_sel;
      7'h1E: reg_rdata = {5'b0, rt_rd_flag};
      default: reg_rdata = 8'h00;
    endcase
  end

endmodule
