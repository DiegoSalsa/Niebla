// SPDX-License-Identifier: MIT
#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float timeSeconds;
};
void main() {
    vec2 uv = qt_TexCoord0;
    float edge = smoothstep(0.0, 0.22, uv.x) * (1.0 - smoothstep(0.62, 1.0, uv.x));
    float ridge = 0.49 + 0.06 * sin(uv.x * 11.0 - timeSeconds * 0.15);
    float veil = 1.0 - smoothstep(0.0, 0.48, abs(uv.y - ridge));
    float bands = 0.75 + 0.25 * sin(uv.x * 22.0 + uv.y * 8.0 - timeSeconds * 0.27);
    float alpha = qt_Opacity * edge * veil * bands * 0.75;
    fragColor = vec4(vec3(0.70, 0.72, 0.84) * alpha, alpha);
}
