#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float phase;
    vec2 imageScale;
    vec4 wLight;
};

layout(binding = 1) uniform sampler2D source;

void main() {
    vec2 uv = (qt_TexCoord0 - 0.5) * imageScale + 0.5;
    float y = uv.y;
    float depth = clamp((y - 0.562) / 0.438, 0.0, 1.0);

    // Keep the building, pool coping and foreground foliage in focus.
    float top = max(0.566, 0.765 - 0.258 * uv.x);
    float right = 0.861 - (y - 0.565) * 0.847;
    float bottom = 0.927 + (uv.x - 0.055) * 0.145;
    float left = mix(0.15, 0.057, smoothstep(0.78, 0.90, y));
    float water = smoothstep(top + 0.002, top + 0.020, y)
        * smoothstep(left + 0.002, left + 0.023, uv.x)
        * (1.0 - smoothstep(right - 0.018, right - 0.002, uv.x))
        * (1.0 - smoothstep(bottom - 0.016, bottom - 0.004, y));

    float primary = sin(y * 175.0 + uv.x * 16.0 - phase * 45.0);
    float secondary = sin(y * 278.0 - uv.x * 34.0 + phase * 34.0);
    float swell = 0.78 + 0.22 * sin(phase * 21.0 + uv.x * 11.0);
    vec2 shift = vec2((primary + 0.55 * secondary) * mix(0.0025, 0.012, depth),
                      (primary - 0.45 * secondary) * mix(0.0009, 0.006, depth));
    vec4 color = texture(source, clamp(uv + shift * water * swell, 0.0, 1.0));
    float reflection = primary * 0.084 + secondary * 0.038;
    color.rgb *= 1.0 + reflection * water;
    vec3 base = color.rgb;
    float luma = dot(base, vec3(.2126, .7152, .0722));
    vec3 morning = pow(base, vec3(.78, .82, .72)) * vec3(1.10, .97, 1.07);
    morning += vec3(.053, .020, .043) * (1.0 - luma);
    vec3 noon = pow(mix(base, vec3(luma), .34), vec3(.59, .64, .56));
    noon = noon * vec3(.98, 1.09, 1.22) + vec3(.10, .15, .19) * (1.0 - luma);
    float sky = 1.0 - smoothstep(.35, .60, y);
    noon = mix(noon, vec3(.53, .71, .88), sky * .20);
    vec3 nightBase = base;
    if (wLight.w > 0.0) {
        const vec2 sunCenter = vec2(.168, .434);
        float disk = length((uv - sunCenter) * vec2(1.777, 1.0));
        if (disk < .055) {
            vec3 leftSky = texture(source, vec2(.132, uv.y)).rgb;
            vec3 rightSky = texture(source, vec2(.204, uv.y)).rgb;
            vec3 surroundingSky = mix(leftSky, rightSky, smoothstep(.132, .204, uv.x));
            nightBase = mix(nightBase, surroundingSky, 1.0 - smoothstep(.039, .055, disk));
        }
        float sunsetGlow = (1.0 - smoothstep(.035, .26, distance(uv, vec2(.17, .43)))) * (1.0 - water);
        float nightLuma = dot(nightBase, vec3(.2126, .7152, .0722));
        nightBase = mix(nightBase, vec3(nightLuma) * vec3(.76, .84, 1.06), sunsetGlow * .76);
    }
    vec3 midnight = nightBase * vec3(.21, .29, .56) + vec3(.010, .015, .042);
    float streetLights = smoothstep(.49, .75, luma) * smoothstep(.44, .51, y) * (1.0 - smoothstep(.56, .64, y));
    midnight += nightBase * streetLights * vec3(.21, .24, .18);
    midnight += vec3(.026, .020, .040) * water;
    vec3 lighted = morning*wLight.x + noon*wLight.y + base*wLight.z + midnight*wLight.w;
    fragColor = vec4(clamp(lighted, 0.0, 1.0), color.a) * qt_Opacity;
}
