// One outstanding write to GPIO_DATA. Advance the pattern after an OKAY response.
module axi_lite_master (
    input  logic        clk,
    input  logic        reset_n,
    input  logic        tick,

    output logic [8:0]  awaddr,
    output logic        awvalid,
    input  logic        awready,
    output logic [31:0] wdata,
    output logic [3:0]  wstrb,
    output logic        wvalid,
    input  logic        wready,
    input  logic [1:0]  bresp,
    input  logic        bvalid,
    output logic        bready
);
    logic [3:0] pattern;

    assign awaddr = '0;
    assign wdata  = {28'b0, pattern};
    assign wstrb  = 4'hf;

    always_ff @(posedge clk) begin
        if (!reset_n) begin
            pattern <= 4'b0001;
            awvalid <= 1'b0;
            wvalid  <= 1'b0;
            bready  <= 1'b0;
        end else if (!bready) begin
            if (tick) begin
                awvalid <= 1'b1;
                wvalid  <= 1'b1;
                bready  <= 1'b1;
            end
        end else begin
            // AXI accepts address and data independently, in either order.
            if (awready) awvalid <= 1'b0;
            if (wready)  wvalid  <= 1'b0;
            if (bvalid) begin
                bready <= 1'b0;
                if (bresp == 2'b00) pattern <= {pattern[2:0], pattern[3]};
            end
        end
    end
endmodule
