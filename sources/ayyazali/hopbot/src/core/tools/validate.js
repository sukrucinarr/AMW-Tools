// Checks a custom tool's input against its JSON schema. With eager input
// streaming the API doesn't validate inputs, and a cut-off stream can leave a
// partial object, so every custom tool input is checked here before it runs.
// Covers the subset of JSON Schema HopBot's tools use: flat objects of strings,
// booleans, integers and arrays of strings, with enums. Strict tool schemas
// can't carry numeric or length bounds, so those live in a separate `limits`
// map ({ field: { minimum, maximum, maxLength, minItems, maxItems, pattern } })
// that is checked here and never sent to the API.

/** Returns an error message, or null when the input is valid. */
export function validateToolInput(tool, input, limits = {}) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return 'input must be an object';
  const { properties = {}, required = [] } = tool.input_schema;
  for (const key of required) {
    if (!(key in input)) return `missing required field "${key}"`;
  }
  for (const [key, value] of Object.entries(input)) {
    const spec = properties[key];
    if (!spec) return `unexpected field "${key}"`;
    const problem = checkValue(key, { ...spec, ...limits[key] }, value);
    if (problem) return problem;
  }
  return null;
}

function checkValue(key, spec, value) {
  switch (spec.type) {
    case 'string':
      if (typeof value !== 'string') return `"${key}" must be a string`;
      if (spec.maxLength !== undefined && value.length > spec.maxLength) return `"${key}" must be at most ${spec.maxLength} characters`;
      if (spec.pattern && !new RegExp(spec.pattern).test(value)) return `"${key}" is not in the expected format`;
      break;
    case 'boolean':
      if (typeof value !== 'boolean') return `"${key}" must be true or false`;
      break;
    case 'integer':
      if (!Number.isInteger(value)) return `"${key}" must be a whole number`;
      if (spec.minimum !== undefined && value < spec.minimum) return `"${key}" must be at least ${spec.minimum}`;
      if (spec.maximum !== undefined && value > spec.maximum) return `"${key}" must be at most ${spec.maximum}`;
      break;
    case 'array':
      if (!Array.isArray(value)) return `"${key}" must be a list`;
      if (spec.minItems !== undefined && value.length < spec.minItems) return `"${key}" needs at least ${spec.minItems} items`;
      if (spec.maxItems !== undefined && value.length > spec.maxItems) return `"${key}" can have at most ${spec.maxItems} items`;
      for (const item of value) {
        const problem = checkValue(`${key}[]`, spec.items ?? {}, item);
        if (problem) return problem;
      }
      break;
    default:
      break;
  }
  if (spec.enum && !spec.enum.includes(value)) return `"${key}" must be one of ${spec.enum.join(', ')}`;
  return null;
}

/** Throws the error format the agent loop returns for invalid inputs. */
export function assertValidInput(tool, input, limits) {
  const problem = validateToolInput(tool, input, limits);
  if (problem) throw new Error(JSON.stringify({ INVALID_INPUT: problem }));
}
