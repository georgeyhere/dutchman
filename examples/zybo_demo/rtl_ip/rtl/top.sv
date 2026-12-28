module top (
    input  wire       clk,
    output wire [3:0] leds
);
    // Both wizards use No_buffer and share the same 125 MHz clock input.
    wire clk_in, clk_125, clk_100, clk_50;
    wire locked_100, locked_50, reset_100_n, reset_50_n;

    IBUF input_buffer (.I(clk),    .O(clk_in));
    BUFG clock_buffer (.I(clk_in), .O(clk_125));

    clk_wiz_0 axi_clock (
        .clk_in1  (clk_125),
        .clk_out1 (clk_100),
        .locked   (locked_100)
    );

    clk_wiz_1 heartbeat_clock (
        .clk_in1  (clk_125),
        .clk_out1 (clk_50),
        .locked   (locked_50)
    );

    wire locked = locked_100 && locked_50;
    reset_sync axi_reset  (.clk(clk_100), .locked(locked), .reset_n(reset_100_n));
    reset_sync slow_reset (.clk(clk_50),  .locked(locked), .reset_n(reset_50_n));

    wire level;
    heartbeat timer (.clk(clk_50), .reset_n(reset_50_n), .level(level));

    // Synchronize the toggle before detecting either edge in the AXI domain.
    (* ASYNC_REG = "TRUE" *) logic [1:0] sync;
    logic previous;

    always_ff @(posedge clk_100) begin
        if (!reset_100_n) begin
            sync     <= '0;
            previous <= 1'b0;
        end else begin
            sync     <= {sync[0], level};
            previous <= sync[1];
        end
    end

    wire [8:0]  awaddr;
    wire [31:0] wdata;
    wire [3:0]  wstrb;
    wire [1:0]  bresp;
    wire awvalid, awready, wvalid, wready, bvalid, bready;

    axi_lite_master writer (
        .clk     (clk_100),
        .reset_n (reset_100_n),
        .tick    (sync[1] ^ previous),
        .awaddr  (awaddr),
        .awvalid (awvalid),
        .awready (awready),
        .wdata   (wdata),
        .wstrb   (wstrb),
        .wvalid  (wvalid),
        .wready  (wready),
        .bresp   (bresp),
        .bvalid  (bvalid),
        .bready  (bready)
    );

    axi_gpio_0 gpio (
        .s_axi_aclk    (clk_100),
        .s_axi_aresetn (reset_100_n),
        .s_axi_awaddr  (awaddr),
        .s_axi_awvalid (awvalid),
        .s_axi_awready (awready),
        .s_axi_wdata   (wdata),
        .s_axi_wstrb   (wstrb),
        .s_axi_wvalid  (wvalid),
        .s_axi_wready  (wready),
        .s_axi_bresp   (bresp),
        .s_axi_bvalid  (bvalid),
        .s_axi_bready  (bready),
        .s_axi_araddr  (9'b0),
        .s_axi_arvalid (1'b0),
        .s_axi_arready (),
        .s_axi_rdata   (),
        .s_axi_rresp   (),
        .s_axi_rvalid  (),
        .s_axi_rready  (1'b0),
        .gpio_io_o     (leds)
    );
endmodule
