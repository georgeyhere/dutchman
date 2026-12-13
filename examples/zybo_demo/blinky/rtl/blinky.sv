// Four LEDs counting from the 125 MHz Zybo system clock.
module blinky (
    input  logic       clk,
    output logic [3:0] leds
);
    logic [26:0] count = '0;
    always_ff @(posedge clk) count <= count + 1'b1;
    assign leds = count[26:23];
endmodule
