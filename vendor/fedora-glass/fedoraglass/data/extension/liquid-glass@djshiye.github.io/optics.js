// The glass's optics in GLSL: the lens's profile and the light on its edge. Shared word for
// word by the Shell's shader (glass.js) and the app's preview (fedoraglass/gui/qml/
// FedoraGlass/shaders/glass.frag, where a test checks it is pasted unchanged), so the
// preview draws the edge, the light and the bend the desktop gets after Apply.
// Plain strings with no imports: the unit tests and the login screen read it as it is.
// Everything comes in as a parameter or a uniform both shaders declare by the same name
// (IOR; and lens_share, refr_amt and refr_h for the lens's profile).

// The lens's profile, shared by the pixel stage (SHADER) and the vertex stage (ADAPT_VERTEX).
export const LENS_PROFILE = `// The rounded edge's profile: a squircle, (1 - x^4)^(1/4) with x 1 at the edge and
// 0 where the flat top begins. Flat for most of the way, then curving faster
// and faster towards the edge, with no visible line where the curve starts
// (a quarter circle bends from its first px). Returns -dz/dr, outward.
const float LENS_REACH = 0.16;
float squircleSlope(float x) {
    float x3 = x * x * x;
    float k = max(1.0 - x3 * x, 0.0);
    return x3 / max(pow(k, 0.75), 0.03);
}

// How far a ray through the rounded edge moves sideways, per px of glass, x of
// the way down the bevel (0 on the flat top, 1 at the edge), along the edge's normal.
float bendAt(float x, float squircle) {
    float s = squircle > 0.5 ? squircleSlope(x) * 1.6 : x / max(sqrt(max(1.0 - x * x, 0.0)), 0.06);
    vec3 R = refract(vec3(0.0, 0.0, -1.0), normalize(vec3(s, 0.0, 1.0)), 1.0 / IOR);
    return -R.x / max(-R.z, 0.2);
}

// The glass at rest (nothing pressed), for a shape of half size h without its pad:
// how thick the slab is, and how wide its rounded edge. On the panel and menus both
// grow with the glass, as Apple's does (Glisse reaches 0.45 of the short side), so a
// big menu bends its backdrop in a band you can see, not only in its outer px; the
// edge is a share of the short side there, a quarter of it on a menu and more on a
// thin bar, which is nearly all lens. refr_h (the app's lens width) sets the least.
float lensDepth(vec2 h) {
    float shortSide = 2.0 * min(h.x, h.y);
    return lens_share > 0.5 ? max(refr_amt, min(LENS_REACH * shortSide, 72.0)) : refr_amt;
}
float lensBevel(vec2 h) {
    float shortSide = 2.0 * min(h.x, h.y);
    float share = mix(0.36, 0.25, smoothstep(48.0, 160.0, shortSide));
    return lens_share > 0.5
        ? min(clamp(share * shortSide, refr_h, 2.6 * refr_h), 0.45 * shortSide)
        : min(refr_h, 0.35 * min(h.x, h.y));
}

// Where the bend would begin to grow faster than K px per px (see unfold). The bend
// is convex in x, so that point is found by halving.
float unfoldKnee(float K, float squircle) {
    float lo = 0.0, hi = 1.0;
    for (int i = 0; i < 9; i++) {
        float m = 0.5 * (lo + hi);
        if (bendAt(m + 0.004, squircle) - bendAt(m - 0.004, squircle) > K * 0.008)
            hi = m;
        else
            lo = m;
    }
    return lo;
}
`;

// Light, colour and grain, shared by the Shell's glass and the app's preview.
export const OPTICS_GLSL = `
// Where a view ray, refracted into glass of index n at normal N, meets the
// backdrop under a thickness th.
vec2 throughGlass(vec3 N, float n, float th) {
    vec3 R = refract(vec3(0.0, 0.0, -1.0), N, 1.0 / n);
    return R.xy * th / max(-R.z, 0.2);
}

// Cauchy's equation, fitted so n(550 nm) = IOR; B grows with dispersion.
float cauchy(float um, float B) {
    return IOR + B * (1.0 / (um * um) - 1.0 / 0.3025);
}

// 1/255 dither: no banding in big soft gradients, and a hint of grain.
// Fine material grain: interleaved gradient noise, a blue-noise-like dither
// with no clumps, so big blurred gradients never band. -0.5..0.5.
float grain(vec2 p) {
    return fract(52.9829189 * fract(dot(floor(p), vec2(0.06711056, 0.00583715)))) - 0.5;
}

// A normal jitter of a few thousandths: invisible as such, it only keeps the
// lens from looking machined.
vec2 jitter(vec2 p) {
    return vec2(grain(p), grain(p.yx + 17.0)) * 0.006;
}

// Where the light comes from: the room's light, turned towards the pointer
// while it is near, so the shadow, caustic and reflections answer to one light.
// The turn is measured against the pane's own half size (h), so it is gradual
// all the way across: the light comes from the side only with the pointer at or
// past an end, and is the room's light with the pointer in the middle. Up to
// 1.5.27 it pointed straight at the pointer from the middle: on a long, thin
// bar it swung from the side to straight above within a few px as the pointer
// passed the middle, and the taskbar's whole top edge flashed.
vec2 lightDir(vec2 toPtr, vec2 h, vec2 rest, float k) {
    vec2 Lp = clamp(toPtr / max(h, vec2(1.0)), -1.0, 1.0);
    return normalize(mix(rest, Lp, k) + vec2(1e-4));
}

// Caustic: the rounded edge focuses light onto the backdrop on the side away
// from the light, so the shaded rim gets a soft band of the backdrop's own
// light, clearly brighter. The lift is even in lightness (L*), so it reads the
// same on every shaded side, short sides and end caps included, over dark
// backdrops and bright ones; over black there is nothing to lift. c is a
// straight (not premultiplied) colour.
vec3 caustic(vec3 c, vec2 n, vec2 L, float x, vec2 h) {
    float facing = smoothstep(-0.25, 0.35, dot(-n, L));
    // Strongest just inside the edge, fading evenly to nothing across the bevel:
    // light gathered at the rim, not a band with an inner edge. x: 1 at the
    // edge, 0 where the flat top begins.
    float gather = x * smoothstep(1.0, 0.88, x);
    // No light gathers here (the caustic lies in the outer px of the edge, on the side
    // away from the light): the colour stays as it is, and the six powers below, which
    // would only hand it back, are not worked out.
    if (facing * gather <= 0.0)
        return c;
    float wide = smoothstep(30.0, 80.0, min(h.x, h.y));   // 0 on a thin bar, 1 on a menu
    float dL = 15.0 * facing * gather * mix(0.85, 1.0, wide);
    vec3 lin = pow(max(c, vec3(0.0)), vec3(2.2));
    float Y = max(dot(lin, vec3(0.2126, 0.7152, 0.0722)), 1e-6);
    // Gathered light is never more saturated than the light around it: ease the
    // glass's colour a little towards its own grey where the light gathers (same
    // lightness, same hue), which also leaves vivid colours room to brighten.
    // A thin bar is nearly all edge, so it eases less.
    lin = mix(vec3(Y), lin, 1.0 - 0.25 * mix(0.6, 1.0, wide) * facing * gather);
    float Ls = 116.0 * pow(Y, 1.0 / 3.0) - 16.0;
    float Ln = Ls + dL * smoothstep(0.0, 20.0, Ls);
    float Yn = pow((Ln + 16.0) / 116.0, 3.0);
    // Brighter in the backdrop's own hue, as far as its fullest channel allows;
    // past that a little of the light comes in whiter on soft colours only, so a
    // vivid colour never turns pale or dusty: there the lift stays short instead.
    float mc = max(lin.r, max(lin.g, lin.b));
    vec3 up = lin * min(Yn / Y, 1.0 / max(mc, 1e-6));
    float left = Yn - dot(up, vec3(0.2126, 0.7152, 0.0722));
    float room = dot(vec3(1.0) - up, vec3(0.2126, 0.7152, 0.0722));
    float soft = min(lin.r, min(lin.g, lin.b)) / max(mc, 1e-6);   // 1 grey, 0 vivid
    up += (vec3(1.0) - up) * clamp(left / max(room, 1e-4), 0.0, 0.08 * soft * soft);
    return pow(up, vec3(1.0 / 2.2));
}

// The thin line of light along the very edge. Strongest where the edge faces the
// light and on the opposite side (at 40%), so it peaks at the corners and fades
// along straight sides, and a faint trace stays all the way round. 0..1.
// The light on the rim as iOS 26 draws it (measured by Glisse, MIT): brightest at
// the very edge and gone about 1.2 px in. It lights the sides that face the light
// and, by its reflection, the opposite ones, and fades out over the corners in
// between, so a long straight edge gets a calm line, never a glare.
float rimLine(float inside, vec2 n, vec2 L) {
    float facing = abs(dot(n, L));
    float along = inside / (1.22 * (1.0 + 0.25 * facing));
    if (along >= 1.0)
        return 0.0;
    return pow(facing, 1.5) * (1.0 - pow(along, 1.5)) * smoothstep(0.0, 0.25, inside);
}

// The glass's own edge: a half px line all the way round, faint white on dark glass.
float edgeLine(float inside) {
    return smoothstep(0.0, 0.2, inside) * (1.0 - smoothstep(0.4, 0.9, inside));
}

// The glint: a studio light caught on the rounded edge, the soft crescent that makes
// thick glass look like you could touch it. It lies a few px inside the edge, on the
// curve of the bevel, and is bright only where the edge turns to face the light (the
// corner towards it) and, at 40 %, the corner across from it. Along the straight
// sides it fades to almost nothing, so a long bar never gets a white line.
// inside: px in from the edge; reach: how far in the crescent lies (px). 0..1.
float glint(float inside, vec2 n, vec2 L, float w) {
    float d = dot(n, L);
    // 1 where the edge runs diagonally (a corner), 0 along a straight side.
    float corner = smoothstep(0.15, 0.85, 1.0 - abs(abs(n.x) - abs(n.y)));
    float lobe = (pow(max(d, 0.0), 8.0) + 0.45 * pow(max(-d, 0.0), 8.0)) * mix(0.3, 1.0, corner);
    if (lobe < 0.004)
        return 0.0;
    float u = (inside - w) / (0.5 * w);
    return lobe * exp(-u * u) * smoothstep(0.2, 1.0, inside);
}

vec3 vivid(vec3 c, float k) {
    float l = dot(c, vec3(0.213, 0.715, 0.072));
    return max(mix(vec3(l), c, k), 0.0);
}
`;
