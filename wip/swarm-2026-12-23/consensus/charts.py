import sys
p=sys.argv[1]; s=open(p).read()
def r(a,b):
    global s
    assert s.count(a)==1,(s.count(a),a[:90]); s=s.replace(a,b)
r("""                            fillcolor: '#e8e8e8',
                            line: {width: 0}
""","""                            fillcolor: '#e8e8e8',
                            line: {width: 0},
                            // Shapes cover the traces by default, mean dot included.
                            layer: 'below'
""")
r("""line: {color: '#ddd', width: 2, dash: 'dash'}
""","""line: {color: '#ddd', width: 2, dash: 'dash'},
                            layer: 'below'
""")
r("""                        xaxis: {title: 'Week', zeroline: false, gridcolor: '#f0f0f0'},
""","""                        // Without an explicit order, weeks missing from the first
                        // outlet's line are put after its last one.
                        xaxis: {title: 'Week', zeroline: false, gridcolor: '#f0f0f0', categoryorder: 'category ascending'},
""")
open(p,'w').write(s)
