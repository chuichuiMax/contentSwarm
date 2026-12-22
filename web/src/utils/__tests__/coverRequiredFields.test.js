import assert from 'node:assert/strict'
import test from 'node:test'

import { missingCoverRequiredFieldLabels } from '../coverRequiredFields.js'

const caseCover = {
  fillable_fields: [
    {
      kind: 'text',
      key: 'field_1',
      label: '——法式复古',
      semanticRole: 'design_style',
      constraints: { required: true, maxChars: 6 }
    },
    {
      kind: 'text',
      key: 'field_2',
      label: '236㎡',
      semanticRole: 'project_area',
      constraints: { required: true, maxChars: 4 }
    },
    {
      kind: 'text',
      key: 'field_3',
      label: '长沙润府',
      semanticRole: 'project_name',
      constraints: { required: true, maxChars: 4 }
    }
  ]
}

test('missingCoverRequiredFieldLabels reports empty building name', () => {
  assert.deepEqual(
    missingCoverRequiredFieldLabels(caseCover, {
      设计风格: '复合写意',
      外框面积: '190',
      楼盘信息: ''
    }),
    ['楼盘信息']
  )
})

test('missingCoverRequiredFieldLabels accepts filled cover facts', () => {
  assert.deepEqual(
    missingCoverRequiredFieldLabels(caseCover, {
      设计风格: '复合写意',
      外框面积: '190',
      楼盘信息: '洋湖天序'
    }),
    []
  )
})

test('missingCoverRequiredFieldLabels ignores narrative title fields', () => {
  assert.deepEqual(
    missingCoverRequiredFieldLabels(
      {
        fillable_fields: [
          {
            kind: 'text',
            key: 'title',
            label: '主标题',
            semanticRole: 'title',
            constraints: { required: true, maxChars: 12 }
          }
        ]
      },
      {}
    ),
    []
  )
})
