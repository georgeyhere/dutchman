// Shared AXI4-Lite BFM tasks for tool-free SystemVerilog testbenches.
// Expects the enclosing bench to declare: clk, req (axil_req_t), rsp (axil_rsp_t).
`ifndef AXIL_BFM_SVH
`define AXIL_BFM_SVH

task automatic axil_init();
    req = '0;
endtask

task automatic axil_write(
    input  logic [31:0] addr,
    input  logic [31:0] data,
    input  logic [3:0]  strb,
    input  int          aw_delay,
    input  int          w_delay,
    output logic [1:0]  resp
);
    fork
        begin
            repeat (aw_delay) @(posedge clk);
            req.awaddr  <= addr;
            req.awprot  <= 3'b000;
            req.awvalid <= 1'b1;
            do @(posedge clk); while (!rsp.awready);
            req.awvalid <= 1'b0;
        end
        begin
            repeat (w_delay) @(posedge clk);
            req.wdata  <= data;
            req.wstrb  <= strb;
            req.wvalid <= 1'b1;
            do @(posedge clk); while (!rsp.wready);
            req.wvalid <= 1'b0;
        end
    join

    req.bready <= 1'b1;
    do @(posedge clk); while (!rsp.bvalid);
    resp = rsp.bresp;
    req.bready <= 1'b0;
endtask

task automatic axil_read(
    input  logic [31:0] addr,
    output logic [31:0] data,
    output logic [1:0]  resp
);
    req.araddr  <= addr;
    req.arprot  <= 3'b000;
    req.arvalid <= 1'b1;
    do @(posedge clk); while (!rsp.arready);
    req.arvalid <= 1'b0;

    req.rready <= 1'b1;
    do @(posedge clk); while (!rsp.rvalid);
    data = rsp.rdata;
    resp = rsp.rresp;
    req.rready <= 1'b0;
endtask

`endif
