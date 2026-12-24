import { strict as assert } from 'node:assert'
import { describe, it } from 'node:test'

import { contentTypeSelectOptions } from '../content_creation_types.js'

describe('contentTypeSelectOptions', () => {
  it('includes enabled start-work types in the knowledge-base dropdown', () => {
    const options = contentTypeSelectOptions([
      { name: '工艺施工展示', enabled: true },
      { name: '装修案例分享', enabled: true },
      { name: '开工', enabled: true },
      { name: '装修报价清单', enabled: false }
    ])
    assert.deepEqual(
      options.map((item) => item.label),
      ['工艺施工展示', '装修案例分享', '开工']
    )
    assert.equal(options.find((item) => item.label === '开工')?.value, 'CT08')
  })
})
