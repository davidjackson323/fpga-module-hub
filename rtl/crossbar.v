// crossbar.v - the fabric interconnect.
//
// Any source can drive any destination. Destinations are physical pins (slot
// signals, FPGA->MCU lines), so the crossbar is a mux per destination rather
// than a shared bus - nothing ever contends.
//
// An open-drain destination (I2C) drives low or releases; every other
// destination drives its source value when enabled.

module crossbar #(
    parameter NSRC  = 111,
    parameter NDEST = 96
) (
    input  wire [NSRC-1:0]  src_val,
    input  wire [NDEST*7-1:0] dest_src,
    input  wire [NDEST-1:0] dest_en,
    output wire [NDEST-1:0] dest_val
);

  genvar g;
  generate
    for (g = 0; g < NDEST; g = g + 1) begin : g_mux
      wire [6:0] s = dest_src[g*7 +: 7];
      assign dest_val[g] = dest_en[g] ? src_val[s] : 1'b0;
    end
  endgenerate

endmodule
