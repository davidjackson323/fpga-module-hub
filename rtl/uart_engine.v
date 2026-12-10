// uart_engine.v - UART transmitter and receiver.
//
// The receiver samples the addressed device's pin (ENG_FB) at 4x the baud
// rate, so a module on the carrier does not need its own UART: the FPGA
// frames the bytes and hands them to the MCU over an FPGA->MCU line.

module uart_engine (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [15:0] div,        // clock cycles per quarter bit
    input  wire [7:0]  tx_data,
    input  wire        tx_start,
    input  wire        rx_in,
    input  wire        rx_pop,
    output reg         tx_o,
    output reg         tx_busy,
    output reg [7:0]   rx_data,
    output reg         rx_valid,
    output reg [4:0]   rx_count
);

  localparam [2:0] S_IDLE  = 3'd0,
                   S_START = 3'd1,
                   S_DATA  = 3'd2,
                   S_STOP  = 3'd3;

  reg [2:0]  state;
  reg [15:0] q;
  reg [1:0]  phase;
  reg [3:0]  bitidx;
  reg [7:0]  rxshift;

  wire [17:0] quarter = {2'b0, div};

  // --- transmit -----------------------------------------------------
  reg [17:0] txq;
  reg [3:0]  txbit;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      tx_o    <= 1'b1;
      tx_busy <= 1'b0;
      txq     <= 18'd0;
      txbit   <= 4'd0;
    end else begin
      if (tx_start && !tx_busy) begin
        tx_busy <= 1'b1;
        txq     <= 18'd0;
        txbit   <= 4'd0;
        tx_o    <= 1'b0;      // start bit
      end else if (tx_busy) begin
        if (txq >= quarter) begin
          txq <= 18'd0;
          if (txbit == 4'd0) begin
            tx_o  <= tx_data[0];
            txbit <= 4'd1;
          end else if (txbit <= 4'd7) begin
            tx_o  <= tx_data[txbit];
            txbit <= txbit + 4'd1;
          end else if (txbit == 4'd8) begin
            tx_o  <= 1'b1;    // stop bit
            txbit <= 4'd9;
          end else begin
            tx_busy <= 1'b0;
          end
        end else begin
          txq <= txq + 18'd1;
        end
      end
    end
  end

  // --- receive ------------------------------------------------------
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state    <= S_IDLE;
      phase    <= 2'd0;
      q        <= 16'd0;
      bitidx   <= 4'd0;
      rxshift  <= 8'd0;
      rx_data  <= 8'd0;
      rx_valid <= 1'b0;
      rx_count <= 5'd0;
    end else begin
      rx_valid <= 1'b0;
      if (rx_pop && rx_count != 5'd0) begin
        rx_count <= rx_count - 5'd1;
      end

      if (q >= quarter) begin
        q     <= 16'd0;
        phase <= phase + 2'd1;
        if (phase == 2'd0) begin
          // sample in the middle of a bit
          case (state)
            S_IDLE: begin
              if (!rx_in) begin
                state  <= S_DATA;
                bitidx <= 4'd0;
              end
            end
            S_DATA: begin
              rxshift <= {rxshift[6:0], rx_in};
              if (bitidx == 4'd7) begin
                rx_data  <= {rxshift[6:0], rx_in};
                rx_valid <= 1'b1;
                rx_count <= rx_count + 5'd1;
                state    <= S_STOP;
              end else begin
                bitidx <= bitidx + 4'd1;
              end
            end
            default: ;
          endcase
        end
      end else begin
        q <= q + 16'd1;
      end
    end
  end

endmodule
