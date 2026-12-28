// Assert immediately on loss of lock. Release after two local clock edges.
module reset_sync (
    input  logic clk,
    input  logic locked,
    output logic reset_n
);
    (* ASYNC_REG = "TRUE" *) logic [1:0] sync = '0;

    always_ff @(posedge clk or negedge locked) begin
        if (!locked) sync <= '0;
        else         sync <= {sync[0], 1'b1};
    end

    assign reset_n = sync[1];
endmodule
