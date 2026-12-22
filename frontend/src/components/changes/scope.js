import { navigateWorkspace, selectedDataset, state } from '../../store'

export function settings() {
  return {metric:state.changeMetric, group_by:state.changeGroup, comparison:state.changeMode,
          expected_version:selectedDataset.value?.version}
}

export function switchPage(report) {
  navigateWorkspace(report ? 'reports' : 'behaviors', state.dataset, {
    changeMetric:state.changeMetric, changeGroup:state.changeGroup, changeMode:state.changeMode,
    ...(report ? {reportTab:'analysis'} : {behaviorTab:'changes'}),
  })
}
