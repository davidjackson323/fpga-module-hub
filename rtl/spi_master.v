// spi_master.v - SPI master for the modules on the SPI bus.
//
// Mode 0 (CPOL=0, CPHA=0), MSB first. The clock, MOSI and chip-select are
// crossbar *sources*: the plan decides which slot pin each one lands on, so
// one engine drives every SPI module on the carrier.
//
// MISO is not a source - it is the addressed device's pin, sampled through
// ENG_FB. Chip-select follows from the same index, so the engine asserts the
// CS of the slot that owns the MISO pin.

module spi_master (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [5:0] div,          // half period in clock cycles (0 -> 1)
    input  wire       start,        // one cycle pulse
    input  wire [7:0] tx_data,
    input  wire       rx_sampled,   // MISO level of the addressed device
    input  wire       rx_pop,       // the host has taken the received byte
    input  wire       cs_sel,       // chip select to assert
    output reg        sck,
    output reg        mosi,
    output reg        cs_active,
    output reg [7:0]  rx_data,
    output reg        rx_valid,
    output reg        busy
);

  localparam [1:0] S_IDLE = 2'd0,
                   S_RUN  = 2'd1,
                   S_DONE = 2'd2;

  reg [1:0] state;
  reg [6:0] bitidx;
  reg [7:0] rxshift;
  reg [5:0] cnt;

  wire [5:0] half = (div == 6'd0) ? 6'd1 : div;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state     <= S_IDLE;
      bitidx    <= 7'd0;
      rxshift   <= 8'd0;
      cnt       <= 6'd0;
      sck       <= 1'b0;
      mosi      <= 1'b0;
      cs_active <= 1'b0;
      rx_data   <= 8'd0;
      rx_valid  <= 1'b0;
      busy      <= 1'b0;
    end else begin
      if (rx_pop) rx_valid <= 1'b0;
      case (state)
        S_IDLE: begin
          if (start) begin
            busy      <= 1'b1;
            cs_active <= 1'b1;
            bitidx    <= 7'd7;
            rxshift   <= 8'd0;
            mosi      <= tx_data[7];
            sck       <= 1'b0;
            cnt       <= 6'd0;
            state     <= S_RUN;
          end
        end

        S_RUN: begin
          if (cnt != 6'd0) begin
            cnt <= cnt - 6'd1;
          end else begin
            cnt <= half - 6'd1;
            if (!sck) begin
              // rising edge: the device presents its bit
              sck <= 1'b1;
              if (bitidx == 7'd0) begin
                rx_data  <= {rxshift[6:0], rx_sampled};
                rx_valid <= 1'b1;
                busy     <= 1'b0;
                cs_active <= 1'b0;
                state    <= S_DONE;
              end else begin
                rxshift <= {rxshift[6:0], rx_sampled};
              end
            end else begin
              // falling edge: present the next bit
              sck  <= 1'b0;
              mosi <= tx_data[bitidx - 7'd1];
              bitidx <= bitidx - 7'd1;
            end
          end
        end

        S_DONE: begin
          state <= S_IDLE;
        end

        default: state <= S_IDLE;
      endcase
    end
  end

endmodule
