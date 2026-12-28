`timescale 1ns/1ps

module axi_lite_master_tb;
    logic clk = 0;
    logic reset_n = 0;
    logic tick = 0;
    logic awready = 0, wready = 0, bvalid = 0;
    logic [1:0] bresp = 0;
    wire [8:0] awaddr;
    wire [31:0] wdata;
    wire [3:0] wstrb;
    wire awvalid, wvalid, bready;

    always #5 clk = ~clk;
    axi_lite_master dut (.*);

    // Drive and check on falling edges, away from the rising-edge handshakes.
    task automatic check_write(input logic [3:0] expected,
                               input logic address_first,
                               input logic [1:0] response);
        tick = 1;
        @(negedge clk);
        tick = 0;
        repeat (2) begin
            if ({awvalid, wvalid, awaddr, wstrb, wdata} !==
                {2'b11, 9'b0, 4'hf, 28'b0, expected}) $fatal(1, "Unstable write");
            @(negedge clk);
        end

        awready = address_first;
        wready = !address_first;
        @(negedge clk);
        if (awvalid !== !address_first || wvalid !== address_first)
            $fatal(1, "Wrong channel accepted");

        awready = !address_first;
        wready = address_first;
        @(negedge clk);
        awready = 0;
        wready = 0;
        if ({awvalid, wvalid, bready} !== 3'b001) $fatal(1, "Expected response phase");

        bresp = response;
        bvalid = 1;
        @(negedge clk);
        bvalid = 0;
        if ({awvalid, wvalid, bready} !== 3'b000) $fatal(1, "Expected idle");
    endtask

    initial begin
        repeat (3) @(negedge clk);
        reset_n = 1;
        check_write(1, 1, 2'b00);
        check_write(2, 0, 2'b10);
        check_write(2, 1, 2'b00);
        check_write(4, 0, 2'b00);
        check_write(8, 1, 2'b00);
        check_write(1, 0, 2'b00);
        $display("PASS: independent AXI handshakes, error retry and LED wraparound");
        $finish;
    end
endmodule
