`timescale 1ns/1ps

module tb_led_ctrl;
    import axil_pkg::*;

    localparam logic [31:0] REG_CONTROL = 32'h0000_0000;
    localparam logic [31:0] REG_STATUS  = 32'h0000_0004;
    localparam logic [31:0] REG_SCRATCH = 32'h0000_0008;
    localparam logic [31:0] REG_INVALID = 32'h0000_0010;

    logic      clk = 1'b0;
    logic      reset_n = 1'b0;
    axil_req_t req;
    axil_rsp_t rsp;
    logic [3:0] leds;

    always #5 clk = ~clk;

    led_ctrl dut (
        .clk_i    (clk),
        .reset_ni (reset_n),
        .req_i    (req),
        .rsp_o    (rsp),
        .leds_o   (leds)
    );

    `include "axil_bfm.svh"

    task automatic fail(input string msg);
        $display("DUTCHMAN: FAIL %s", msg);
        $finish;
    endtask

    task automatic do_reset();
        axil_init();
        reset_n = 1'b0;
        repeat (4) @(posedge clk);
        reset_n = 1'b1;
        repeat (2) @(posedge clk);
    endtask

    task automatic run_reset();
        logic [31:0] data;
        logic [1:0]  resp;
        do_reset();
        if (leds !== 4'h0) fail("leds non-zero after reset");
        axil_read(REG_CONTROL, data, resp);
        if (resp !== AXIL_RESP_OKAY || data !== 32'h0) fail("CONTROL non-zero after reset");
        axil_read(REG_SCRATCH, data, resp);
        if (resp !== AXIL_RESP_OKAY || data !== 32'h0) fail("SCRATCH non-zero after reset");
    endtask

    task automatic run_magic();
        logic [31:0] data;
        logic [1:0]  resp;
        do_reset();
        axil_read(REG_STATUS, data, resp);
        if (resp !== AXIL_RESP_OKAY) fail("STATUS read returned error");
        if (data[31:16] !== 16'hD07C) fail("unexpected MAGIC_ID");
    endtask

    task automatic run_scratch(input int seed);
        logic [31:0] pattern, data;
        logic [1:0]  resp;
        do_reset();
        pattern = 32'hA500_005A ^ seed;
        // Exercise W-before-AW ordering.
        axil_write(REG_SCRATCH, pattern, 4'hF, 2, 0, resp);
        if (resp !== AXIL_RESP_OKAY) fail("SCRATCH full write failed");
        axil_read(REG_SCRATCH, data, resp);
        if (resp !== AXIL_RESP_OKAY || data !== pattern) fail("SCRATCH readback mismatch");

        // Exercise AW-before-W and byte strobe masking (update byte 1 only).
        axil_write(REG_SCRATCH, 32'h0000_CC00, 4'b0010, 0, 2, resp);
        if (resp !== AXIL_RESP_OKAY) fail("SCRATCH byte write failed");
        axil_read(REG_SCRATCH, data, resp);
        if (data !== {pattern[31:16], 8'hCC, pattern[7:0]}) fail("SCRATCH byte-strobe mismatch");
    endtask

    task automatic run_leds();
        logic [31:0] data;
        logic [1:0]  resp;
        do_reset();
        axil_write(REG_CONTROL, 32'h0000_000A, 4'hF, 0, 0, resp);
        if (resp !== AXIL_RESP_OKAY) fail("CONTROL write failed");
        @(posedge clk);
        if (leds !== 4'b1010) fail("leds mismatch in normal mode");

        axil_write(REG_CONTROL, 32'h0000_001A, 4'hF, 0, 0, resp);
        if (resp !== AXIL_RESP_OKAY) fail("CONTROL invert write failed");
        @(posedge clk);
        if (leds !== 4'b0101) fail("leds mismatch in inverted mode");

        axil_read(REG_STATUS, data, resp);
        if (resp !== AXIL_RESP_OKAY || data[3:0] !== 4'b0101) fail("STATUS leds mismatch");
    endtask

    task automatic run_slverr();
        logic [31:0] data;
        logic [1:0]  resp;
        do_reset();
        axil_write(REG_STATUS, 32'hDEAD_BEEF, 4'hF, 0, 0, resp);
        if (resp !== AXIL_RESP_SLVERR) fail("write to RO STATUS did not return SLVERR");
        axil_write(REG_INVALID, 32'h1234_5678, 4'hF, 0, 0, resp);
        if (resp !== AXIL_RESP_SLVERR) fail("write to invalid offset did not return SLVERR");
        axil_read(REG_INVALID, data, resp);
        if (resp !== AXIL_RESP_SLVERR) fail("read from invalid offset did not return SLVERR");
    endtask

    initial begin
        string test_name;
        string wave_file;
        int seed;

        test_name = "reset";
        seed = 1;
        void'($value$plusargs("TEST=%s", test_name));
        void'($value$plusargs("SEED=%d", seed));
        if ($value$plusargs("WAVES=%s", wave_file)) begin
            $dumpfile(wave_file);
            $dumpvars(0, tb_led_ctrl);
        end

        case (test_name)
            "reset":   run_reset();
            "magic":   run_magic();
            "scratch": run_scratch(seed);
            "leds":    run_leds();
            "slverr":  run_slverr();
            default:   fail($sformatf("unknown test '%s'", test_name));
        endcase

        $display("DUTCHMAN: PASS %s", test_name);
        $finish;
    end
endmodule
