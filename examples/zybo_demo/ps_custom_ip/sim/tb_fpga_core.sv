`timescale 1ns/1ps

// Subsystem / pipeline bench: instantiates fpga_core directly with an AXI4-Lite BFM
// standing in for the Zynq PS (100% tool-free, zero Xilinx simulation libraries).
module tb_fpga_core;
    import axil_pkg::*;

    localparam logic [31:0] BASE_ADDR   = 32'h43C0_0000;
    localparam logic [31:0] REG_CONTROL = BASE_ADDR + 32'h00;
    localparam logic [31:0] REG_STATUS  = BASE_ADDR + 32'h04;
    localparam logic [31:0] REG_SCRATCH = BASE_ADDR + 32'h08;

    logic       clk = 1'b0;
    logic       reset_n = 1'b0;
    axil_req_t  req;
    axil_rsp_t  rsp;
    logic [3:0] leds;

    always #5 clk = ~clk;

    fpga_core dut (
        .clk_i      (clk),
        .reset_ni   (reset_n),
        .axil_req_i (req),
        .axil_rsp_o (rsp),
        .leds_o     (leds)
    );

    `include "axil_bfm.svh"

    task automatic fail(input string msg);
        $display("DUTCHMAN: FAIL %s", msg);
        $finish;
    endtask

    initial begin
        string wave_file;
        int seed;
        logic [31:0] data;
        logic [1:0]  resp;

        seed = 1;
        void'($value$plusargs("SEED=%d", seed));
        if ($value$plusargs("WAVES=%s", wave_file)) begin
            $dumpfile(wave_file);
            $dumpvars(0, tb_fpga_core);
        end

        axil_init();
        reset_n = 1'b0;
        repeat (4) @(posedge clk);
        reset_n = 1'b1;
        repeat (2) @(posedge clk);

        axil_read(REG_STATUS, data, resp);
        if (resp !== AXIL_RESP_OKAY || data[31:16] !== 16'hD07C) begin
            fail("fpga_core magic ID check failed");
        end

        axil_write(REG_SCRATCH, 32'h1357_2468 ^ seed, 4'hF, 0, 0, resp);
        if (resp !== AXIL_RESP_OKAY) fail("fpga_core scratch write failed");
        axil_read(REG_SCRATCH, data, resp);
        if (resp !== AXIL_RESP_OKAY || data !== (32'h1357_2468 ^ seed)) begin
            fail("fpga_core scratch readback failed");
        end

        for (int i = 0; i < 4; i++) begin
            axil_write(REG_CONTROL, (32'h1 << i), 4'hF, 0, 0, resp);
            if (resp !== AXIL_RESP_OKAY) fail("fpga_core LED write failed");
            @(posedge clk);
            if (leds !== (4'h1 << i)) fail("fpga_core LED pattern mismatch");
        end

        $display("DUTCHMAN: PASS");
        $finish;
    end
endmodule
