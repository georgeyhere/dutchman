// Small one-entry ready/valid register used to qualify source-IP packaging.
module skid_buffer #(
    parameter integer WIDTH = 8
) (
    input  wire                 aclk,
    input  wire                 aresetn,
    input  wire [WIDTH-1:0]     s_axis_tdata,
    input  wire                 s_axis_tvalid,
    output wire                 s_axis_tready,
    output reg  [WIDTH-1:0]     m_axis_tdata,
    output reg                  m_axis_tvalid,
    input  wire                 m_axis_tready
);
    assign s_axis_tready = !m_axis_tvalid || m_axis_tready;
    always @(posedge aclk) begin
        if (!aresetn) begin
            m_axis_tvalid <= 1'b0;
            m_axis_tdata <= {WIDTH{1'b0}};
        end else if (s_axis_tready) begin
            m_axis_tvalid <= s_axis_tvalid;
            if (s_axis_tvalid)
                m_axis_tdata <= s_axis_tdata;
        end
    end
endmodule
