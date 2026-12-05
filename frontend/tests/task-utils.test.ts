import assert from 'node:assert/strict';
import test from 'node:test';
import {
  hsvToRgb,
  parseHexColor,
  rgbToHex,
  rgbToHsv,
  validateCreateTask,
} from '../src/lib/task-utils.ts';

test('validateCreateTask requires task name, label name, and at least one file', () => {
  assert.deepEqual(validateCreateTask('   ', '', 0), {
    name: 'Please specify a task name.',
    labelName: 'Please specify a name',
    files: 'Please upload at least one file.',
  });
  assert.deepEqual(validateCreateTask('License Plate OCR v2', 'Plate', 2), {});
});

test('hex and HSV/RGB conversions parse and round-trip Figma default #22194D', () => {
  assert.equal(parseHexColor('xyz'), null);
  const parsed = parseHexColor('#22194d');
  assert.deepEqual(parsed, { r: 34, g: 25, b: 77 });
  assert.equal(rgbToHex(parsed!), '22194D');

  const roundTrip = hsvToRgb(rgbToHsv(parsed!));
  assert.equal(rgbToHex(roundTrip), '22194D');
});
