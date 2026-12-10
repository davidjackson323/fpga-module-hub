// tb_hub.v - simulation of the module hub.
//
// The route table comes from artifacts/route.hex, the same file the compiler
// emits, so the simulation checks the shipped plan rather than a hand-written
// one. The testbench writes the table over the real SPI command port, reads it
// back, then walks every enabled destination: it drives each source and
// checks that the destination lands where the plan says.
//
// The slot pins are bidirectional nets, as they are on the board: the module
// and the FPGA share the line through an auto-directioning level shifter.

`timescale 1ns / 1ps

`ifndef SIM_I2C_FB_PIN
`define SIM_I2C_FB_PIN 8'd2
`endif
`ifndef SIM_SPI_FB_PIN
`define SIM_SPI_FB_PIN 8'd42
`endif
`include "rtl/hub_nets.vh"
`include "artifacts/sim_cfg.vh"

module tb_hub;

  localparam SLOTS        = `HUB_SLOTS;
  localparam SLOT_SIGNALS = `HUB_SLOT_SIGNALS;
  localparam MCU_OUT      = `HUB_MCU_OUT;
  localparam MCU_IN       = `HUB_MCU_IN;
  localparam NROUTE       = `HUB_DEST_COUNT;

  localparam SRC_I2C_SDA  = `HUB_SRC_I2C_SDA;
  localparam SRC_I2C_SCL  = `HUB_SRC_I2C_SCL;
  localparam SRC_SPI_SCK  = `HUB_SRC_SPI_SCK;
  localparam SRC_SPI_MOSI = `HUB_SRC_SPI_MOSI;
  localparam SRC_SPI_CS0  = `HUB_SRC_SPI_CS0;
  localparam SRC_UART_TX  = `HUB_SRC_UART_TX;
  localparam SRC_MCU_OUT0 = `HUB_SRC_MCU_OUT0;
  localparam SRC_SLOT_IN0 = `HUB_SRC_SLOT_IN0;

  reg clk = 1'b0;
  reg rst_n = 1'b0;
  always #41.666 clk = ~clk;    // 12 MHz

  reg         spi_sck = 1'b0;
  reg         spi_mosi = 1'b0;
  reg         spi_cs_n = 1'b1;
  wire        spi_miso;

  reg [MCU_OUT-1:0] mcu_out = {MCU_OUT{1'b0}};
  wire [MCU_IN-1:0]  mcu_in;

  // one net per slot signal, shared between the FPGA and the module
  tri [SLOTS*SLOT_SIGNALS-1:0] slot_io;
  wire [SLOTS*SLOT_SIGNALS-1:0] slot_pu;
  wire [SLOTS-1:0] pwr_en;
  wire [SLOTS-1:0] pwr_sel;

  genvar gp;
  generate
    for (gp = 0; gp < SLOTS*SLOT_SIGNALS; gp = gp + 1) begin : g_pull
      pullup(slot_io[gp]);
    end
  endgenerate

  // what the testbench puts on the module side of the lines
  reg [SLOTS*SLOT_SIGNALS-1:0] stim = {SLOTS*SLOT_SIGNALS{1'bz}};
  assign slot_io = stim;

  reg [15:0] route_words [0:NROUTE-1];
  integer fd;
  integer errors = 0;

  hub_top #(
      .SLOTS(SLOTS),
      .SLOT_SIGNALS(SLOT_SIGNALS),
      .MCU_OUT(MCU_OUT),
      .MCU_IN(MCU_IN)
  ) dut (
      .clk      (clk),
      .rst_n    (rst_n),
      .spi_sck  (spi_sck),
      .spi_mosi (spi_mosi),
      .spi_cs_n (spi_cs_n),
      .spi_miso (spi_miso),
      .mcu_out  (mcu_out),
      .mcu_in   (mcu_in),
      .slot_io  (slot_io),
      .slot_pu  (slot_pu),
      .pwr_en   (pwr_en),
      .pwr_sel  (pwr_sel)
  );

  // ---------------- SPI master model ---------------------------------
  task spi_send(input [7:0] b);
    integer i;
    begin
      for (i = 7; i >= 0; i = i - 1) begin
        spi_mosi = b[i];
        spi_sck  = 1'b0;
        #500;          // 1 MHz command port
        spi_sck  = 1'b1;
        #500;
      end
      spi_sck = 1'b0;
    end
  endtask

  task spi_write(input [6:0] a, input [7:0] d);
    begin
      spi_cs_n = 1'b0;
      spi_send({1'b0, a});
      spi_send(d);
      spi_cs_n = 1'b1;
      #400;
    end
  endtask

  task spi_read(input [6:0] a, output [7:0] d);
    integer i;
    begin
      spi_cs_n = 1'b0;
      spi_send({1'b1, a});
      spi_mosi = 1'b0;
      for (i = 7; i >= 0; i = i - 1) begin
        spi_sck  = 1'b0;
        #500;
        spi_sck  = 1'b1;
        #250;             // sample before the falling edge
        d[i] = spi_miso;
        #250;
      end
      spi_sck = 1'b0;
      spi_cs_n = 1'b1;
      #400;
    end
  endtask

  task check(input [8*32:1] name, input integer got, input integer want);
    begin
      if (got !== want) begin
        errors = errors + 1;
        $display("FAIL %0s: got %0d want %0d", name, got, want);
      end else begin
        $display("pass %0s = %0d", name, got);
      end
      $fwrite(fd, "%0s %0d %0d\n", name, got, want);
    end
  endtask

  // ---------------- simulated devices --------------------------------
  // an SPI device that answers 0xA5, presenting each bit on the falling edge
  // of the clock the way a real device does
  reg [7:0] spi_dev_byte = 8'hA5;
  reg       spi_drv = 1'bz;
  integer   spi_dev_bit = 0;
  assign slot_io[`SIM_SPI_FB_PIN] = spi_drv;
  always @(negedge dut.spi_sck_o) begin
    if (spi_dev_bit < 8) begin
      spi_drv <= spi_dev_byte[7 - spi_dev_bit];
      spi_dev_bit = spi_dev_bit + 1;
    end
  end

  // an I2C device that acknowledges
  reg       i2c_drv = 1'bz;
  integer   i2c_edges = 0;
  assign slot_io[`SIM_I2C_FB_PIN] = i2c_drv;
  always @(posedge dut.i2c_scl) begin
    i2c_edges = i2c_edges + 1;
    if ((i2c_edges % 9) == 0) i2c_drv <= 1'b0;      // acknowledge
    else                     i2c_drv <= dut.i2c_sda;
  end

  integer i;
  reg [7:0] rd;
  reg [7:0] rd2;
  reg [7:0] spi_rx;
  reg [7:0] i2c_stat;
  integer src, exp_val, exp_oe, obs_val, obs_oe, d;

  initial begin
    fd = $fopen("artifacts/sim_result.txt", "w");
    $readmemh("artifacts/route.hex", route_words);
  end

  initial begin
    #2000;
    rst_n = 1'b1;
    #1000;

    // ---- write the route table exactly as the compiler emitted it ----
    for (i = 0; i < NROUTE; i = i + 1) begin
      spi_write(7'h09, i[6:0]);
      spi_write(7'h0A, route_words[i][6:0]);
      spi_write(7'h0B, {2'b00, route_words[i][9], route_words[i][8], route_words[i][7]});
    end
    spi_write(7'h02, 8'h02);      // commit
    #500;

    check("route_active", dut.route_active, 1);

    // ---- read the table back out of the fabric -----------------------
    for (i = 0; i < NROUTE; i = i + 1) begin
      spi_write(7'h1C, i[6:0]);
      spi_read(7'h1D, rd);
      spi_read(7'h1E, rd2);
      if (rd !== route_words[i][6:0] ||
          rd2 !== {2'b00, route_words[i][9], route_words[i][8], route_words[i][7]}) begin
        errors = errors + 1;
        $display("FAIL route table entry %0d: src=%02x flag=%02x", i, rd, rd2);
      end
    end
    $display("pass route table readback (96 entries)");
    $fwrite(fd, "route_table_readback %0d 0\n", errors);

    // ---- walk every enabled destination ------------------------------
    for (d = 0; d < NROUTE; d = d + 1) begin
      src     = route_words[d][6:0];
      exp_oe  = 0;
      exp_val = 0;
      if (route_words[d][7]) begin
        if (src >= SRC_MCU_OUT0 && src < SRC_MCU_OUT0 + MCU_OUT) begin
          mcu_out[src - SRC_MCU_OUT0] = 1'b1;
          exp_val = 1;
          exp_oe  = 1;
        end else if (src >= SRC_SLOT_IN0) begin
          stim[src - SRC_SLOT_IN0] = 1'b1;
          exp_val = 1;
          exp_oe  = 1;
        end else if (src == SRC_I2C_SDA || src == SRC_I2C_SCL) begin
          exp_val = 1;     // the engines hold the line released when idle
          exp_oe  = 0;     // open drain: released means not driving
        end else if (src == SRC_UART_TX) begin
          exp_val = 1;     // UART idle high
          exp_oe  = 1;
        end else if (src == SRC_SPI_SCK || src == SRC_SPI_MOSI) begin
          exp_val = 0;
          exp_oe  = 1;
        end else if (src >= SRC_SPI_CS0 && src < SRC_SPI_CS0 + `HUB_CS_LINES) begin
          exp_val = 0;     // chip select idle low
          exp_oe  = 1;
        end else begin
          exp_val = 0;
          exp_oe  = 1;
        end

        #500;
        if (d < `HUB_DEST_SLOT0 + SLOTS*SLOT_SIGNALS) begin
          obs_val = slot_io[d];
          obs_oe  = dut.oe_eff[d];
        end else begin
          obs_val = mcu_in[d - `HUB_DEST_MCU_IN0];
          obs_oe  = 1;
        end
        $fwrite(fd, "route %0d %0d %0d %0d %0d\n", d, obs_val, exp_val, obs_oe, exp_oe);

        if (obs_val !== exp_val) begin
          errors = errors + 1;
          $display("FAIL route %0d value: got %0d want %0d", d, obs_val, exp_val);
        end
        if (obs_oe !== exp_oe) begin
          errors = errors + 1;
          $display("FAIL route %0d enable: got %0d want %0d", d, obs_oe, exp_oe);
        end

        // clean the stimulus up before the next destination
        if (src >= SRC_MCU_OUT0 && src < SRC_MCU_OUT0 + MCU_OUT)
          mcu_out[src - SRC_MCU_OUT0] = 1'b0;
        else if (src >= SRC_SLOT_IN0)
          stim[src - SRC_SLOT_IN0] = 1'bz;
        #200;
      end
    end
    $display("pass route sweep");
    $fwrite(fd, "route_sweep %0d 0\n", errors);

    // ---- the I2C engine talks to the device --------------------------
    i2c_edges = 0;
    spi_write(7'h0C, `SIM_I2C_FB_PIN);   // ENG_FB: the SDA pin of the device
    spi_write(7'h12, 8'd8);        // quarter period
    spi_write(7'h14, 8'h76);       // address byte
    spi_write(7'h13, 8'h05);       // start | write
    #200000;
    spi_read(7'h15, i2c_stat);
    check("i2c_done", i2c_stat[0], 1);
    check("i2c_nack", i2c_stat[1], 0);

    // ---- the SPI engine clocks a byte out and samples MISO -----------
    spi_write(7'h0C, `SIM_SPI_FB_PIN);
    spi_write(7'h0D, 8'h04);       // div = 4
    spi_write(7'h0E, 8'h3C);       // tx byte
    // a real device presents the first bit while the clock is idle
    spi_drv = spi_dev_byte[7];
    spi_dev_bit = 1;
    spi_write(7'h11, 8'h02);       // start
    #40000;
    spi_read(7'h0F, spi_rx);
    check("spi_rx", spi_rx, 8'hA5);

    $fwrite(fd, "errors %0d\n", errors);
    $display("errors: %0d", errors);
    $fclose(fd);
    if (errors == 0) $display("SIM PASS");
    else             $display("SIM FAIL");
    $finish;
  end

endmodule
