// Thin board/vendor top-level shell:
//   - Instantiates ps_soc_wrapper (Zynq PS7 + AXI GPIO for slide switches)
//   - Bridges the BD's flat m_axil_* ports to packed axil_req_t/axil_rsp_t
//   - Instantiates the portable fpga_core driving the four Zybo LEDs
`include "axil_connect.svh"

module top
    import axil_pkg::*;
(
    inout  wire [14:0] DDR_addr,
    inout  wire [2:0]  DDR_ba,
    inout  wire        DDR_cas_n,
    inout  wire        DDR_ck_n,
    inout  wire        DDR_ck_p,
    inout  wire        DDR_cke,
    inout  wire        DDR_cs_n,
    inout  wire [3:0]  DDR_dm,
    inout  wire [31:0] DDR_dq,
    inout  wire [3:0]  DDR_dqs_n,
    inout  wire [3:0]  DDR_dqs_p,
    inout  wire        DDR_odt,
    inout  wire        DDR_ras_n,
    inout  wire        DDR_reset_n,
    inout  wire        DDR_we_n,

    inout  wire        FIXED_IO_ddr_vrn,
    inout  wire        FIXED_IO_ddr_vrp,
    inout  wire [53:0] FIXED_IO_mio,
    inout  wire        FIXED_IO_ps_clk,
    inout  wire        FIXED_IO_ps_porb,
    inout  wire        FIXED_IO_ps_srstb,

    input  wire [3:0]  sws,
    output wire [3:0]  leds
);
    logic      pl_clk;
    logic      pl_aresetn;
    axil_req_t axil_req;
    axil_rsp_t axil_rsp;

    ps_soc_wrapper u_ps_soc (
        .DDR_addr          (DDR_addr),
        .DDR_ba            (DDR_ba),
        .DDR_cas_n         (DDR_cas_n),
        .DDR_ck_n          (DDR_ck_n),
        .DDR_ck_p          (DDR_ck_p),
        .DDR_cke           (DDR_cke),
        .DDR_cs_n          (DDR_cs_n),
        .DDR_dm            (DDR_dm),
        .DDR_dq            (DDR_dq),
        .DDR_dqs_n         (DDR_dqs_n),
        .DDR_dqs_p         (DDR_dqs_p),
        .DDR_odt           (DDR_odt),
        .DDR_ras_n         (DDR_ras_n),
        .DDR_reset_n       (DDR_reset_n),
        .DDR_we_n          (DDR_we_n),
        .FIXED_IO_ddr_vrn  (FIXED_IO_ddr_vrn),
        .FIXED_IO_ddr_vrp  (FIXED_IO_ddr_vrp),
        .FIXED_IO_mio      (FIXED_IO_mio),
        .FIXED_IO_ps_clk   (FIXED_IO_ps_clk),
        .FIXED_IO_ps_porb  (FIXED_IO_ps_porb),
        .FIXED_IO_ps_srstb (FIXED_IO_ps_srstb),
        .sws               (sws),
        .pl_clk            (pl_clk),
        .pl_aresetn        (pl_aresetn),
        `CONNECT_M_AXIL(m_axil_, axil_req, axil_rsp)
    );

    fpga_core u_core (
        .clk_i      (pl_clk),
        .reset_ni   (pl_aresetn),
        .axil_req_i (axil_req),
        .axil_rsp_o (axil_rsp),
        .leds_o     (leds)
    );
endmodule
