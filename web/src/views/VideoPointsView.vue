<template>
  <div class="points-page">
    <section class="cards">
      <article>
        <span>账户可用积分</span>
        <strong>{{ summary.company_balance ?? '-' }}</strong>
      </article>
      <article>
        <span>冻结中</span>
        <strong>{{ summary.company_frozen ?? '-' }}</strong>
      </article>
      <article>
        <span>已消耗积分</span>
        <strong>{{ summary.consumed_points ?? '-' }}</strong>
        <small>约 {{ summary.estimated_tokens ?? '-' }} tokens</small>
      </article>
    </section>
    <section>
      <h3>手动调整</h3>
      <p>正数充值，负数扣减。第一期只有视频生产会自动扣分，内容生产和生图只预留了账本来源。</p>
      <label>账户 <input v-model="form.owner_uid" placeholder="company 或员工 uid" /></label>
      <label>积分 <input v-model.number="form.amount" type="number" /></label>
      <label>说明 <input v-model="form.summary" /></label>
      <a-button type="primary" @click="adjust">确认</a-button>
    </section>
    <section>
      <h3>积分记录</h3>
      <table>
        <thead>
          <tr><th>时间</th><th>来源</th><th>生产</th><th>积分</th><th>状态</th><th>说明</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in summary.ledger || []" :key="item.id">
            <td>{{ item.created_at }}</td>
            <td>{{ item.source }}</td>
            <td>{{ item.task_id || '-' }}</td>
            <td>{{ item.points }}</td>
            <td>{{ statusText(item.status) }}</td>
            <td>{{ item.summary }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import { videoApi } from '@/apis/video_api'

const summary = ref({})
const form = reactive({ owner_uid: 'company', amount: 0, summary: '管理员充值' })

function statusText(value) {
  return { frozen: '冻结', settled: '已扣', released: '已退回' }[value] || value
}
async function load() {
  summary.value = await videoApi.points()
}
async function adjust() {
  await videoApi.adjustPoints(form)
  message.success('积分已调整')
  await load()
}
onMounted(load)
</script>

<style scoped lang="less">
.points-page { padding: 16px; display: flex; flex-direction: column; gap: 16px; background: #f4f6f8; min-height: 100%; }
.cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
article, section { background: #fff; border-radius: 12px; padding: 16px; }
article { display: flex; flex-direction: column; gap: 6px; }
article span, small { color: #667085; }
article strong { font-size: 28px; color: var(--main-color); }
label { display: flex; gap: 8px; align-items: center; margin: 8px 0; }
input { border: 1px solid #e4e7ec; border-radius: 8px; padding: 6px 8px; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 8px; border-bottom: 1px solid #eee; font-size: 13px; }
</style>
