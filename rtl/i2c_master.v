// i2c_master.v - byte level I2C master.
//
// SDA and SCL are open-drain: 1 means "release", 0 means "pull low". They are
// crossbar sources, so every I2C module on the carrier gets the same clock and
// the same data. SDA is sampled from the addressed device's own pin (ENG_FB),
// which is how the carrier carries several I2C devices without a shared wire.
//
// The host drives it one byte at a time:
//   I2C_DATA = byte, then I2C_CMD with start|write  -> sends the byte, reads ack
//   I2C_CMD with read                              -> reads a byte from the device
//   I2C_CMD with stop                              -> releases the bus

module i2c_master (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [7:0] div,          // clock cycles per quarter bit
    input  wire       cmd_start,
    input  wire       cmd_stop,
    input  wire       cmd_write,
    input  wire       cmd_read,
    input  wire       cmd_nack,
    input  wire [7:0] tx_data,
    input  wire       rx_sampled,   // SDA level of the addressed device
    output reg        sda,          // 1 = release, 0 = pull low
    output reg        scl,
    output reg [7:0]  rx_data,
    output reg        done,
    output reg        nak,
    output reg        busy
);

  localparam [2:0] S_IDLE  = 3'd0,
                   S_START = 3'd1,
                   S_BIT   = 3'd2,
                   S_ACK   = 3'd3,
                   S_READ  = 3'd4,
                   S_RACK  = 3'd5,
                   S_STOP  = 3'd6;

  reg [2:0] state;
  reg [1:0] phase;
  reg [3:0] bitidx;
  reg [7:0] rxshift;
  reg [8:0] q;

  wire [8:0] quarter = {1'b0, div, 1'b0};

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state   <= S_IDLE;
      phase   <= 2'd0;
      bitidx  <= 4'd0;
      rxshift <= 8'd0;
      q       <= 9'd0;
      sda     <= 1'b1;
      scl     <= 1'b1;
      rx_data <= 8'd0;
      done    <= 1'b0;
      nak     <= 1'b0;
      busy    <= 1'b0;
    end else begin
      case (state)
        S_IDLE: begin
          busy <= 1'b0;
          if (cmd_start) begin
            busy   <= 1'b1;
            nak    <= 1'b0;
            done   <= 1'b0;   // the flag stays up until the next transaction
            bitidx <= 4'd7;
            q      <= 9'd0;
            phase  <= 2'd0;
            sda    <= 1'b0;     // start: SDA falls while SCL is still high
            scl    <= 1'b1;
            state  <= S_START;
          end else if (cmd_stop) begin
            sda <= 1'b1;
            scl <= 1'b1;
          end
        end

        S_START: begin
          if (q >= quarter) begin
            q     <= 9'd0;
            scl   <= 1'b0;     // SCL low: the first bit may now change
            phase <= 2'd0;
            if (cmd_read) begin
              sda   <= 1'b1;   // release the line, the device drives it
              rxshift <= 8'd0;
              bitidx <= 4'd7;
              state <= S_READ;
            end else begin
              sda   <= tx_data[7];
              state <= S_BIT;
            end
          end else begin
            q <= q + 9'd1;
          end
        end

        // writing a byte: present the bit, raise SCL, lower it, next bit
        S_BIT: begin
          case (phase)
            2'd0: begin
              if (q >= quarter) begin
                q     <= 9'd0;
                scl   <= 1'b1;
                phase <= 2'd1;
              end else begin
                q <= q + 9'd1;
              end
            end
            default: begin
              if (q >= quarter) begin
                q     <= 9'd0;
                scl   <= 1'b0;
                phase <= 2'd0;
                if (bitidx == 4'd0) begin
                  sda   <= 1'b1;    // release for the acknowledge bit
                  state <= S_ACK;
                end else begin
                  bitidx <= bitidx - 4'd1;
                  sda    <= tx_data[bitidx - 4'd1];
                end
              end else begin
                q <= q + 9'd1;
              end
            end
          endcase
        end

        // acknowledge after a byte we sent
        S_ACK: begin
          case (phase)
            2'd0: begin
              if (q >= quarter) begin
                q     <= 9'd0;
                scl   <= 1'b1;
                phase <= 2'd1;
              end else begin
                q <= q + 9'd1;
              end
            end
            default: begin
              if (q >= quarter) begin
                q     <= 9'd0;
                scl   <= 1'b0;
                nak   <= rx_sampled;   // the device holds SDA low to ack
                done  <= 1'b1;
                busy  <= 1'b0;
                state <= S_IDLE;
              end else begin
                q <= q + 9'd1;
              end
            end
          endcase
        end

        // reading a byte: the device drives SDA, we clock it out
        S_READ: begin
          case (phase)
            2'd0: begin
              if (q >= quarter) begin
                q     <= 9'd0;
                scl   <= 1'b1;
                phase <= 2'd1;
              end else begin
                q <= q + 9'd1;
              end
            end
            default: begin
              if (q >= quarter) begin
                q      <= 9'd0;
                scl    <= 1'b0;
                phase  <= 2'd0;
                rxshift <= {rxshift[6:0], rx_sampled};
                if (bitidx == 4'd0) begin
                  rx_data <= {rxshift[6:0], rx_sampled};
                  sda     <= cmd_nack ? 1'b1 : 1'b0;  // we ack, or leave it free
                  state   <= S_RACK;
                end else begin
                  bitidx <= bitidx - 4'd1;
                end
              end else begin
                q <= q + 9'd1;
              end
            end
          endcase
        end

        // the acknowledge clock at the end of a byte we read
        S_RACK: begin
          case (phase)
            2'd0: begin
              if (q >= quarter) begin
                q     <= 9'd0;
                scl   <= 1'b1;
                phase <= 2'd1;
              end else begin
                q <= q + 9'd1;
              end
            end
            default: begin
              if (q >= quarter) begin
                q     <= 9'd0;
                scl   <= 1'b0;
                sda   <= 1'b1;
                done  <= 1'b1;
                busy  <= 1'b0;
                state <= S_IDLE;
              end else begin
                q <= q + 9'd1;
              end
            end
          endcase
        end

        default: state <= S_IDLE;
      endcase
    end
  end

endmodule
