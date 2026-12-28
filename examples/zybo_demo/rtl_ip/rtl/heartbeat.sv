// Toggle every 250 ms at 50 MHz. A change of level survives the clock crossing.
module heartbeat #(
    parameter int PERIOD = 12_500_000
) (
    input  logic clk,
    input  logic reset_n,
    output logic level
);
    logic [$clog2(PERIOD)-1:0] count;

    always_ff @(posedge clk) begin
        if (!reset_n) begin
            count <= '0;
            level <= 1'b0;
        end else if (count == PERIOD - 1) begin
            count <= '0;
            level <= ~level;
        end else begin
            count <= count + 1'b1;
        end
    end
endmodule
