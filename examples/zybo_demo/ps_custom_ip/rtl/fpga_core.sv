// Vendor-agnostic programmable-logic core.
// Keep Xilinx IP and board primitives in top.sv so fpga_core can be simulated
// directly in Verilator or XSim without a block design.
module fpga_core
    import axil_pkg::*;
(
    input  logic        clk_i,
    input  logic        reset_ni,
    input  axil_req_t   axil_req_i,
    output axil_rsp_t   axil_rsp_o,
    output logic [3:0]  leds_o
);
    led_ctrl u_led_ctrl (
        .clk_i    (clk_i),
        .reset_ni (reset_ni),
        .req_i    (axil_req_i),
        .rsp_o    (axil_rsp_o),
        .leds_o   (leds_o)
    );
endmodule
