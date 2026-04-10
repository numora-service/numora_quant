import plotly.graph_objects as go

def numora_template_layout_figure(target_fig: go.Figure)-> go.Figure:
    
    fig = target_fig
    
    fig.update_layout(
        template        = "plotly_dark",
        paper_bgcolor   ="#131722",
        plot_bgcolor    ="#131722",
       
        hovermode       = "x",
        clickmode       = "select+event",
        yaxis          = dict(side="right"),
        margin          = dict(l=0, r=30, t=0, b=30),
        
        xaxis_rangeslider_visible=False,
        
         # margin          = dict(l=20, r=50, t=20, b=20),
    )
    
    fig.update_xaxes(
        showspikes=True,
        spikecolor='rgba(234, 234, 234, 0.5)',
        spikethickness=1,
        spikemode="across",
        spikedash="5px",
        spikesnap="cursor",
    ),


    fig.update_yaxes(
        showspikes=True,
        spikecolor='rgba(234, 234, 234, 0.5)',
        spikethickness=1,
        spikemode="across",
        spikedash="5px",
        spikesnap="cursor"
    ),
    
    return fig

def numora_template_style_candleStick_trace(target_fig: go.Figure)-> go.Figure:
    
    fig = target_fig
    
    fig.update_traces(
        #style
        increasing_line_color='#26A69A', 
        decreasing_line_color='#EF5350',
        increasing=dict(line=dict(width=1)),
        decreasing=dict(line=dict(width=1)),
        
        hoverlabel=dict(
            bgcolor="rgba(0, 0, 0, 0)", 
            bordercolor="rgba(255, 255, 255, 0)", 
            font_color= "rgba(255, 255, 255, 0)",
            font_size=1, 
            font_family="Arial",
            showarrow=False,
            
            ),
        showlegend=False,
    )
    
    return fig

def numora_loading_chart(msg:str) ->go.Figure:
    
    loading_fig = go.Figure()
    
    loading_fig.update_layout(
        title=msg,
        template="plotly_dark",
        paper_bgcolor="#131722",
        plot_bgcolor="#131722",
        xaxis=dict(visible=False),
        yaxis=dict(visible=False)
    )
    
    return loading_fig
