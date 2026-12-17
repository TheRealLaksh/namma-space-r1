// Distances, times and route instructions as a visitor reads them. Pure functions.

/** "3.4 m" below ten metres, "24 m" above. */
export const formatDistance = (metres) => (metres < 9.95 ? `${metres.toFixed(1)} m` : `${Math.round(metres)} m`);

/** "12 s" or "1 min 5 s". */
export function formatTime(seconds) {
  const s = Math.max(1, Math.round(seconds));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

/**
 * One instruction of a route.
 * @param {{type:string, metres?:number, degrees?:number}} step from describeRoute
 * @param {string} [destination] name used for the last step
 * @returns {{icon:string, text:string}}
 */
export function describeStep(step, destination = "") {
  if (step.type === "walk") return { icon: "forward", text: `Walk ${formatDistance(step.metres)}` };
  if (step.type === "arrive") return { icon: "pin", text: destination ? `Arrive at ${destination}` : "Arrive" };
  const side = step.type === "turn-left" ? "left" : "right";
  if (step.degrees > 150) return { icon: `turn-${side}`, text: "Turn around" };
  return { icon: `turn-${side}`, text: step.degrees < 60 ? `Bear ${side}` : `Turn ${side}` };
}

/** Index of the step being carried out after `travelled` metres of the route the steps describe. */
export function currentStep(steps, travelled) {
  let walked = 0;
  for (let i = 0; i < steps.length; i++) {
    if (steps[i].type !== "walk") continue;
    walked += steps[i].metres;
    if (travelled < walked - 0.05) return i;
  }
  return steps.length - 1;
}
