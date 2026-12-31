// Connect a flat Vivado BD master AXI4-Lite port group to packed axil_req_t / axil_rsp_t.
`ifndef AXIL_CONNECT_SVH
`define AXIL_CONNECT_SVH

`define CONNECT_M_AXIL(PFX, REQ, RSP) \
    .``PFX``awaddr  ((REQ).awaddr),   \
    .``PFX``awprot  ((REQ).awprot),   \
    .``PFX``awvalid ((REQ).awvalid),  \
    .``PFX``awready ((RSP).awready),  \
    .``PFX``wdata   ((REQ).wdata),    \
    .``PFX``wstrb   ((REQ).wstrb),    \
    .``PFX``wvalid  ((REQ).wvalid),   \
    .``PFX``wready  ((RSP).wready),   \
    .``PFX``bresp   ((RSP).bresp),    \
    .``PFX``bvalid  ((RSP).bvalid),   \
    .``PFX``bready  ((REQ).bready),   \
    .``PFX``araddr  ((REQ).araddr),   \
    .``PFX``arprot  ((REQ).arprot),   \
    .``PFX``arvalid ((REQ).arvalid),  \
    .``PFX``arready ((RSP).arready),  \
    .``PFX``rdata   ((RSP).rdata),    \
    .``PFX``rresp   ((RSP).rresp),    \
    .``PFX``rvalid  ((RSP).rvalid),   \
    .``PFX``rready  ((REQ).rready)

`endif
