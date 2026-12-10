// cmd_spi.v - SPI slave command port.
//
// Frame (2 bytes, MSB first, mode 0):
//   byte 1: {rd_flag, addr[6:0]}      rd_flag = 1 means "read this register"
//   byte 2: data                       on a write, the value to store
//                                       on a read,  the value returned
//
// The SPI clock is sampled through a synchroniser; the state machine runs on
// the system clock so the register file stays in one domain. The incoming
// bits live in a nine bit shift register, so the byte that comes out is the
// byte that went in - the previous frame cannot bleed into this one.
//
// MISO is combinational from the output shift register. The register file is
// read combinationally, and the value is captured into the output register
// before the master samples it, so the command port needs no read pipeline.
//
// The command port is meant to run at 1 MHz or so: it moves configuration,
// not data.

module cmd_spi (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       sck,
    input  wire       mosi,
    input  wire       cs_n,
    output wire       miso,

    output reg  [6:0] reg_addr,
    output reg  [7:0] reg_wdata,
    output reg        reg_we,
    output reg        reg_rd,
    input  wire [7:0] reg_rdata
);

  localparam [1:0] S_IDLE = 2'd0,
                   S_B1   = 2'd1,
                   S_B2   = 2'd2;

  reg [2:0] sck_sync;
  reg [2:0] mosi_sync;
  reg [2:0] cs_sync;
  wire sck_rise = (sck_sync[2:1] == 2'b01);
  wire sck_fall = (sck_sync[2:1] == 2'b10);

  reg [1:0] state;
  reg [2:0] bitcnt;
  reg [8:0] in_shift;
  reg [7:0] out_shift;
  reg       first_rise;
  reg       rd_frame;      // sticky for the length of the frame

  // the byte that is arriving: valid at the eighth rising edge of a frame
  wire [7:0] byte_in = {in_shift[6:0], mosi_sync[2]};

  assign miso = out_shift[7];

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sck_sync <= 3'b000;
      mosi_sync <= 3'b000;
      cs_sync  <= 3'b111;
    end else begin
      sck_sync <= {sck_sync[1:0], sck};
      mosi_sync <= {mosi_sync[1:0], mosi};
      cs_sync  <= {cs_sync[1:0], cs_n};
    end
  end

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state      <= S_IDLE;
      bitcnt     <= 3'd0;
      in_shift   <= 9'd0;
      out_shift  <= 8'd0;
      first_rise <= 1'b0;
      rd_frame   <= 1'b0;
      reg_addr   <= 7'd0;
      reg_wdata  <= 8'd0;
      reg_we     <= 1'b0;
      reg_rd     <= 1'b0;
    end else begin
      reg_we <= 1'b0;
      reg_rd <= 1'b0;

      // capture the read value one cycle after the address is known
      if (reg_rd) out_shift <= reg_rdata;

      case (state)
        S_IDLE: begin
          rd_frame <= 1'b0;
          if (!cs_sync[2]) begin
            state  <= S_B1;
            bitcnt <= 3'd0;
          end
        end

        S_B1: begin
          if (cs_sync[2]) begin
            state <= S_IDLE;
          end else if (sck_rise) begin
            in_shift <= {in_shift[7:0], mosi_sync[2]};
            if (bitcnt == 3'd7) begin
              // byte 1 done: address plus read flag
              reg_addr   <= byte_in[6:0];
              reg_rd     <= byte_in[7];
              rd_frame   <= byte_in[7];
              state      <= S_B2;
              bitcnt     <= 3'd0;
              first_rise <= 1'b0;
            end else begin
              bitcnt <= bitcnt + 3'd1;
            end
          end
        end

        S_B2: begin
          if (cs_sync[2]) begin
            state <= S_IDLE;
          end else begin
            if (sck_rise) begin
              first_rise <= 1'b1;
              in_shift   <= {in_shift[7:0], mosi_sync[2]};
              if (bitcnt == 3'd7) begin
                if (rd_frame) begin
                  // read frame: the value is already in out_shift
                  state <= S_IDLE;
                end else begin
                  reg_wdata <= byte_in;
                  reg_we    <= 1'b1;
                  state     <= S_IDLE;
                end
              end else begin
                bitcnt <= bitcnt + 3'd1;
              end
            end
            // shift the answer out on the falling edges of the read frame
            if (sck_fall && rd_frame && first_rise) begin
              out_shift <= {out_shift[6:0], 1'b0};
            end
          end
        end

        default: state <= S_IDLE;
      endcase
    end
  end

endmodule
