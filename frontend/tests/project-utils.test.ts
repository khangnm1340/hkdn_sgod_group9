import assert from 'node:assert/strict';
import test from 'node:test';
import {
  hsvToRgb,
  parseHexColor,
  rgbToHex,
  rgbToHsv,
  validateCreateProject,
} from '../src/lib/project-utils.ts';

test('validateCreateProject requires project name, label name, and at least one file', () => {
  assert.deepEqual(validateCreateProject('   ', '', 0), {
    name: 'Please specify a project name.',
    labelName: 'Please specify a name',
    files: 'Please upload at least one file.',
  });
  assert.deepEqual(validateCreateProject('License Plate OCR v2', 'Plate', 2), {});
});

test('hex and HSV/RGB conversions parse and round-trip Figma default #22194D', () => {
  assert.equal(parseHexColor('xyz'), null);
  const parsed = parseHexColor('#22194d');
  assert.deepEqual(parsed, { r: 34, g: 25, b: 77 });
  assert.equal(rgbToHex(parsed!), '22194D');

  const roundTrip = hsvToRgb(rgbToHsv(parsed!));
  assert.equal(rgbToHex(roundTrip), '22194D');
});
