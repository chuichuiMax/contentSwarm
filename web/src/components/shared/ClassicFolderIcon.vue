<template>
  <span class="classic-folder" aria-hidden="true">
    <span class="classic-folder__tab" />
    <span class="classic-folder__body">
      <span class="classic-folder__paper" />
    </span>
  </span>
</template>

<style scoped lang="less">
.classic-folder {
  position: relative;
  display: block;
  width: 68px;
  height: 54px;
}

.classic-folder__tab {
  position: absolute;
  top: 0;
  left: 5px;
  z-index: 1;
  width: 30px;
  height: 11px;
  border-radius: 5px 5px 0 0;
  background: linear-gradient(180deg, #ffe082 0%, #f5c451 100%);
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 45%);
}

.classic-folder__body {
  position: absolute;
  inset: 9px 0 0;
  overflow: hidden;
  border-radius: 5px 7px 7px;
  background: linear-gradient(165deg, #ffdc5c 0%, #f0b429 52%, #d99512 100%);
  box-shadow:
    0 2px 5px rgb(0 0 0 / 14%),
    inset 0 1px 0 rgb(255 255 255 / 35%);
}

.classic-folder__paper {
  position: absolute;
  top: 7px;
  left: 50%;
  width: 24px;
  height: 30px;
  border-radius: 2px;
  background: #fff;
  box-shadow: 0 1px 3px rgb(0 0 0 / 12%);
  transform: translateX(-50%);

  &::after {
    content: '';
    position: absolute;
    top: 0;
    right: 0;
    border: 6px solid #f0f0f0;
    border-bottom-color: transparent;
    border-left-color: transparent;
  }
}
</style>