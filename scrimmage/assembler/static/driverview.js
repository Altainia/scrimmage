// The Driver station camera: where a driver's eyes are and which way they look.
//
// Each alliance wall has three driver stations, numbered 1, 2, 3 from left to right as seen from inside the alliance
// station (the FMS manual). A blue driver looks along the world's +x (blue wall on the drawing's left), so their left
// is +y and blue1 is the station at the highest y; a red driver looks along -x, so red1 is at the lowest y.
// choice: the stations' centers STATION_SPACING apart along the wall, the middle one on the field's center line (an
// approximation of the alliance wall's three openings: no field drawing in the repo gives them).
// The eyes stand BACK behind the wall's face, EYE_HEIGHT up, with a wider view than the other cameras (FOV, as a
// person standing there sees the wall's top in front of them and the field beyond). Looking straight out is yaw 0;
// the start tilts down by PITCH_START so the wall's top is in view. The driver turns their head: yaw (positive to
// their left) up to YAW_LIMIT either way, pitch from PITCH_MIN up to PITCH_MAX.

export const STATION_SPACING = 1.83;   // m: 6 ft
export const EYE_HEIGHT = 1.7, BACK = 1.5;   // m
export const FOV = 65;   // degrees, vertical
export const PITCH_START = -12 * Math.PI / 180;
export const YAW_LIMIT = 100 * Math.PI / 180, PITCH_MIN = -70 * Math.PI / 180, PITCH_MAX = 30 * Math.PI / 180;

// {pos: [x, y, z], dir: [x, y, z] (a unit vector)} for a floor ({pos: its center, size: its half extents}), a station
// ("blue1" ... "red3"; anything else is blue2) and a look ({yaw, pitch} in radians).
export function driverEye(floor, station, look) {
  const [cx, cy] = floor.pos, [hx] = floor.size;
  const m = /^(red|blue)([123])$/.exec(station || "") || [null, "blue", "2"];
  const red = m[1] === "red", n = Number(m[2]);
  const left = red ? -1 : 1;   // the world's y on the driver's left
  const y = cy + left * (2 - n) * STATION_SPACING;
  const x = red ? cx + hx + BACK : cx - hx - BACK;
  const heading = (red ? Math.PI : 0) + look.yaw;
  const c = Math.cos(look.pitch);
  return { pos: [x, y, EYE_HEIGHT], dir: [Math.cos(heading) * c, Math.sin(heading) * c, Math.sin(look.pitch)] };
}

export const startLook = () => ({ yaw: 0, pitch: PITCH_START });

// The look after a drag of (dx, dy) pixels on a view `height` pixels tall: the scene follows the pointer (drag right
// and the view turns left), about one view height per FOV.
export function turnLook(look, dx, dy, height) {
  const k = (FOV * Math.PI / 180) / Math.max(1, height);
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  return { yaw: clamp(look.yaw + dx * k, -YAW_LIMIT, YAW_LIMIT), pitch: clamp(look.pitch + dy * k, PITCH_MIN, PITCH_MAX) };
}
