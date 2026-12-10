// route_table.v - the crossbar's routing table.
//
// 96 destinations x (src 7 bits, enable, pull-up, open-drain) held in a shadow
// bank and copied into the active bank on COMMIT, so a half-written table can
// never take effect on a slot.
//
// Route word layout (bit 0 = LSB):
//   [6:0] source id      [7] drive enable      [8] pull-up      [9] open-drain
//
// The active bank can be read back entry by entry, so the host can confirm
// that the fabric really holds the plan it sent.

module route_table #(
    parameter NDEST = 96
) (
    input  wire                    clk,
    input  wire                    rst_n,
    input  wire                    we_src,
    input  wire                    we_flag,
    input  wire [6:0]              waddr,
    input  wire [6:0]              wdata_src,
    input  wire [2:0]              wdata_flag,
    input  wire                    commit,
    input  wire [6:0]              rdaddr,
    output wire [6:0]              rd_src,
    output wire [2:0]              rd_flag,
    output wire [NDEST*7-1:0]      dest_src,
    output wire [NDEST-1:0]        dest_en,
    output wire [NDEST-1:0]        dest_pull,
    output wire [NDEST-1:0]        dest_od
);

  reg [6:0] shadow_src [0:NDEST-1];
  reg [2:0] shadow_flag [0:NDEST-1];
  reg [6:0] act_src [0:NDEST-1];
  reg [2:0] act_flag [0:NDEST-1];

  integer i;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (i = 0; i < NDEST; i = i + 1) begin
        shadow_src[i]  <= 7'd0;
        shadow_flag[i] <= 3'd0;
        act_src[i]     <= 7'd0;
        act_flag[i]    <= 3'd0;
      end
    end else begin
      if (we_src)  shadow_src[waddr]  <= wdata_src;
      if (we_flag) shadow_flag[waddr] <= wdata_flag;
      if (commit) begin
        for (i = 0; i < NDEST; i = i + 1) begin
          act_src[i]  <= shadow_src[i];
          act_flag[i] <= shadow_flag[i];
        end
      end
    end
  end

  assign rd_src  = act_src[rdaddr];
  assign rd_flag = act_flag[rdaddr];

  genvar g;
  generate
    for (g = 0; g < NDEST; g = g + 1) begin : g_out
      assign dest_src[g*7 +: 7] = act_src[g];
      assign dest_en[g]         = act_flag[g][0];
      assign dest_pull[g]       = act_flag[g][1];
      assign dest_od[g]         = act_flag[g][2];
    end
  endgenerate

endmodule
