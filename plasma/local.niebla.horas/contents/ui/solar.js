.pragma library

const dawn = [1, 0, 0, 0]
const day = [0, 1, 0, 0]
const dusk = [0, 0, 1, 0]
const night = [0, 0, 0, 1]

function sunEvents(date, latitude, longitude) {
    const radians = Math.PI / 180
    const dayOfYear = 1 + (Date.UTC(date.getFullYear(), date.getMonth(), date.getDate())
                      - Date.UTC(date.getFullYear(), 0, 1)) / 86400000
    const phase = 2 * Math.PI * (dayOfYear - 1) / 365.2425
    const timeEquation = 229.18 * (0.000075 + 0.001868 * Math.cos(phase)
                         - 0.032077 * Math.sin(phase) - 0.014615 * Math.cos(2 * phase)
                         - 0.040849 * Math.sin(2 * phase))
    const declination = 0.006918 - 0.399912 * Math.cos(phase) + 0.070257 * Math.sin(phase)
                      - 0.006758 * Math.cos(2 * phase) + 0.000907 * Math.sin(2 * phase)
                      - 0.002697 * Math.cos(3 * phase) + 0.001480 * Math.sin(3 * phase)
    const lat = latitude * radians
    const cosAngle = (Math.cos(90.833 * radians) - Math.sin(lat) * Math.sin(declination))
                   / (Math.cos(lat) * Math.cos(declination))
    if (cosAngle < -1 || cosAngle > 1)
        return [420, 1140]
    const noon = 720 - 4 * longitude - timeEquation - date.getTimezoneOffset()
    const span = 4 * Math.acos(cosAngle) / radians
    return [noon - span, noon + span]
}

function mix(from, to, point) {
    const x = Math.max(0, Math.min(1, point))
    const blend = x * x * (3 - 2 * x)
    return from.map((value, index) => value + (to[index] - value) * blend)
}

function light(date, schedule, latitude, longitude) {
    const fixed = {dawn, day, dusk, night}
    if (Object.prototype.hasOwnProperty.call(fixed, schedule))
        return fixed[schedule]
    const events = schedule === "solar" ? sunEvents(date, latitude, longitude) : [420, 1140]
    const minute = date.getHours() * 60 + date.getMinutes()
    const stages = [
        [0, night], [events[0] - 38, night], [events[0] + 8, dawn],
        [events[0] + 58, day], [events[1] - 55, day], [events[1] + 3, dusk],
        [events[1] + 46, night], [1440, night]
    ]
    for (let index = 1; index < stages.length; index++) {
        const start = stages[index - 1]
        const end = stages[index]
        if (minute <= end[0])
            return mix(start[1], end[1], (minute - start[0]) / Math.max(1, end[0] - start[0]))
    }
    return night
}
