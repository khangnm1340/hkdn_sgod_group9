import assert from 'node:assert/strict';
import test from 'node:test';
import {
  hsvToRgb,
  parseAttributeValues,
  parseHexColor,
  rgbToHex,
  rgbToHsv,
  validateCreateTask,
  type LabelAttribute,
} from '../src/lib/task-utils.ts';

test('validateCreateTask requires task name, label name, and at least one file', () => {
  assert.deepEqual(validateCreateTask('   ', '', 0), {
    name: 'Please specify a task name.',
    labelName: 'Please specify a name',
    files: 'Please upload at least one file.',
  });
  assert.deepEqual(validateCreateTask('License Plate OCR v2', 'Plate', 2), {});
});

test('parseAttributeValues and validateCreateTask validate CVAT-style label attributes', () => {
  assert.deepEqual(parseAttributeValues(' red, blue , red ,, green '), [
    'red',
    'blue',
    'green',
  ]);

  const invalidAttrs: LabelAttribute[] = [
    { id: 'a1', name: '  ', inputType: 'select', values: [], mutable: false },
    { id: 'a2', name: 'Color', inputType: 'number', values: [], mutable: true },
    { id: 'a3', name: 'color', inputType: 'text', values: [], mutable: false },
  ];

  const errs = validateCreateTask('Street OCR', 'Sign', 1, invalidAttrs);
  assert.deepEqual(errs, {
    attributes: {
      a1: {
        name: 'Please specify attribute name',
        values: 'Please specify attribute values',
      },
      a2: {
        values: 'Please specify attribute values',
      },
      a3: {
        name: 'Duplicate attribute name',
      },
    },
  });

  const validAttrs: LabelAttribute[] = [
    { id: 'a1', name: 'Color', inputType: 'select', values: ['red', 'blue'], mutable: false },
    { id: 'a2', name: 'Score', inputType: 'number', values: ['0;100;1'], mutable: true },
    { id: 'a3', name: 'Note', inputType: 'text', values: [], mutable: false },
  ];
  assert.deepEqual(validateCreateTask('Street OCR', 'Sign', 1, validAttrs), {});
});

test('hex and HSV/RGB conversions parse and round-trip Figma default #22194D', () => {
  assert.equal(parseHexColor('xyz'), null);
  const parsed = parseHexColor('#22194d');
  assert.deepEqual(parsed, { r: 34, g: 25, b: 77 });
  assert.equal(rgbToHex(parsed!), '22194D');

  const roundTrip = hsvToRgb(rgbToHsv(parsed!));
  assert.equal(rgbToHex(roundTrip), '22194D');
});

test('validateCreateTask validates image quality, overlap size, and segment size', () => {
  assert.deepEqual(
    validateCreateTask('OCR Task', 'Plate', 1, [], {
      imageQuality: '70',
      overlapSize: '',
      segmentSize: '',
    }),
    {},
  );

  assert.deepEqual(
    validateCreateTask('OCR Task', 'Plate', 1, [], {
      imageQuality: '101',
      overlapSize: '-1',
      segmentSize: '0',
    }),
    {
      imageQuality: 'Image quality must be an integer between 1 and 100.',
      overlapSize: 'Overlap size must be a non-negative integer.',
      segmentSize: 'Segment size must be a positive integer.',
    },
  );

  assert.deepEqual(
    validateCreateTask('OCR Task', 'Plate', 1, [], {
      imageQuality: '70',
      overlapSize: '10',
      segmentSize: '10',
    }),
    {
      overlapSize: 'Overlap size must be less than segment size.',
    },
  );
});
