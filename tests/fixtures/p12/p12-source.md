# Foundation Models from First Principles · P12 §4.2

Scaled dot-product attention uses S = QKᵀ/√dₖ + B, A = softmax over allowed sources, and Y = AV.

For an exact worked example, take $q=[\sqrt2\log2,0]$, keys $[1,0],[0,1],[0,0]$ and values $[2,0],[0,2],[0,0]$, with all three sources allowed and zero bias. The scaled scores are $[\log2,0,0]$, so the weights are $[1/2,1/4,1/4]$ and the output is $[1,1/2]$.

The output coordinates are aggregated value features; neither coordinate identifies a vocabulary probability.
