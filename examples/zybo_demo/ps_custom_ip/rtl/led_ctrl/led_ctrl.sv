// Custom AXI4-Lite LED controller IP (pure portable SystemVerilog, zero vendor IP).
//
// Register map (byte offsets, matching sw/include/led_ctrl_regs.h):
//   0x00 CONTROL (RW): [3:0] LED value, [4] invert LEDs
//   0x04 STATUS  (RO): [3:0] live LED output, [31:16] magic ID (0xD07C)
//   0x08 SCRATCH (RW): 32-bit general-purpose read/write scratchpad
module led_ctrl
    import axil_pkg::*;
(
    input  logic        clk_i,
    input  logic        reset_ni,
    input  axil_req_t   req_i,
    output axil_rsp_t   rsp_o,
    output logic [3:0]  leds_o
);
    localparam logic [7:0]  REG_CONTROL = 8'h00;
    localparam logic [7:0]  REG_STATUS  = 8'h04;
    localparam logic [7:0]  REG_SCRATCH = 8'h08;
    localparam logic [15:0] MAGIC_ID    = 16'hD07C;

    logic [3:0]  ctrl_leds_q;
    logic        ctrl_invert_q;
    logic [31:0] scratch_q;

    // Independent AW/W capture so masters can present address and data in any order.
    logic        aw_seen_q;
    logic [31:0] aw_addr_q;
    logic        w_seen_q;
    logic [31:0] w_data_q;
    logic [3:0]  w_strb_q;

    logic        bvalid_q;
    logic [1:0]  bresp_q;

    logic        rvalid_q;
    logic [31:0] rdata_q;
    logic [1:0]  rresp_q;

    assign leds_o = ctrl_invert_q ? ~ctrl_leds_q : ctrl_leds_q;

    assign rsp_o.awready = !aw_seen_q && !bvalid_q;
    assign rsp_o.wready  = !w_seen_q && !bvalid_q;
    assign rsp_o.bvalid  = bvalid_q;
    assign rsp_o.bresp   = bresp_q;
    assign rsp_o.arready = !rvalid_q;
    assign rsp_o.rvalid  = rvalid_q;
    assign rsp_o.rdata   = rdata_q;
    assign rsp_o.rresp   = rresp_q;

    logic        aw_fire, w_fire, commit_wr;
    logic [31:0] wr_addr, wr_data;
    logic [3:0]  wr_strb;

    always_comb begin
        aw_fire   = req_i.awvalid && rsp_o.awready;
        w_fire    = req_i.wvalid && rsp_o.wready;
        commit_wr = (aw_seen_q || aw_fire) && (w_seen_q || w_fire) && !bvalid_q;
        wr_addr   = aw_seen_q ? aw_addr_q : req_i.awaddr;
        wr_data   = w_seen_q ? w_data_q : req_i.wdata;
        wr_strb   = w_seen_q ? w_strb_q : req_i.wstrb;
    end

    always_ff @(posedge clk_i) begin
        if (!reset_ni) begin
            ctrl_leds_q   <= 4'h0;
            ctrl_invert_q <= 1'b0;
            scratch_q     <= 32'h0;
            aw_seen_q     <= 1'b0;
            aw_addr_q     <= 32'h0;
            w_seen_q      <= 1'b0;
            w_data_q      <= 32'h0;
            w_strb_q      <= 4'h0;
            bvalid_q      <= 1'b0;
            bresp_q       <= AXIL_RESP_OKAY;
            rvalid_q      <= 1'b0;
            rdata_q       <= 32'h0;
            rresp_q       <= AXIL_RESP_OKAY;
        end else begin
            // Write channel
            if (bvalid_q && req_i.bready) begin
                bvalid_q <= 1'b0;
            end

            if (commit_wr) begin
                aw_seen_q <= 1'b0;
                w_seen_q  <= 1'b0;
                bvalid_q  <= 1'b1;
                case (wr_addr[7:0])
                    REG_CONTROL: begin
                        if (wr_strb[0]) begin
                            ctrl_leds_q   <= wr_data[3:0];
                            ctrl_invert_q <= wr_data[4];
                        end
                        bresp_q <= AXIL_RESP_OKAY;
                    end
                    REG_SCRATCH: begin
                        for (int b = 0; b < 4; b++) begin
                            if (wr_strb[b]) begin
                                scratch_q[b*8 +: 8] <= wr_data[b*8 +: 8];
                            end
                        end
                        bresp_q <= AXIL_RESP_OKAY;
                    end
                    default: begin
                        bresp_q <= AXIL_RESP_SLVERR;
                    end
                endcase
            end else begin
                if (aw_fire) begin
                    aw_seen_q <= 1'b1;
                    aw_addr_q <= req_i.awaddr;
                end
                if (w_fire) begin
                    w_seen_q <= 1'b1;
                    w_data_q <= req_i.wdata;
                    w_strb_q <= req_i.wstrb;
                end
            end

            // Read channel
            if (rvalid_q && req_i.rready) begin
                rvalid_q <= 1'b0;
            end else if (req_i.arvalid && rsp_o.arready) begin
                rvalid_q <= 1'b1;
                case (req_i.araddr[7:0])
                    REG_CONTROL: begin
                        rdata_q <= {27'd0, ctrl_invert_q, ctrl_leds_q};
                        rresp_q <= AXIL_RESP_OKAY;
                    end
                    REG_STATUS: begin
                        rdata_q <= {MAGIC_ID, 12'd0, leds_o};
                        rresp_q <= AXIL_RESP_OKAY;
                    end
                    REG_SCRATCH: begin
                        rdata_q <= scratch_q;
                        rresp_q <= AXIL_RESP_OKAY;
                    end
                    default: begin
                        rdata_q <= 32'h0;
                        rresp_q <= AXIL_RESP_SLVERR;
                    end
                endcase
            end
        end
    end
endmodule
