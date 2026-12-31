const FIELD_LABELS: Record<string, string> = {
  school: '学校',
  academicYear: '学年',
  semester: '学期',
  course: '课程',
  planNumber: '教案编号',
  teachingGroup: '教研组',
  teacher: '任课教师',
  teachingObject: '教学对象',
  teachDate: '授课日期',
  week: '周次',
  session: '课次',
  plannedHours: '计划学时',
  contentTitle: '课题名称',
  contentDetail: '内容补充',
  teachingPurpose: '教学目的',
  knowledgeGoals: '知识目标（可测）',
  abilityGoals: '能力目标（可操作）',
  qualityGoals: '素质目标（可观察）',
  keyPoints: '教学重点与难点',
  teachingMethods: '教学方法',
  teachingResources: '教学资源',
  activityFlow: '八步教学流程',
}

const STEP_LABELS: Record<string, string> = {
  introduction: '一、复习与导入',
  learningGoals: '二、明确学习目标',
  knowledgeLearning: '三、知识学习',
  taskImplementation: '四、工作任务实施',
  assessment: '五、课程考核',
  summary: '六、课堂小结',
  homework: '七、布置作业',
  reflection: '八、教学反思',
}

const STEP_SUB_LABELS: Record<string, string> = {
  mainContent: '主要内容',
  teacherActivity: '教师活动',
  studentActivity: '学生活动',
  minutes: '预计分钟数',
  evidence: '学习证据',
}

export function resolveFieldLabel(path: string): string {
  const clean = (path || '').trim()
  if (!clean) return '待完善项'
  if (FIELD_LABELS[clean]) return FIELD_LABELS[clean]
  const match = /^activityFlow\.([a-zA-Z]+)(?:\.([a-zA-Z]+))?$/.exec(clean)
  if (match) {
    const stepLabel = STEP_LABELS[match[1]]
    if (stepLabel) {
      return match[2] ? `${stepLabel} · ${STEP_SUB_LABELS[match[2]] ?? match[2]}` : stepLabel
    }
  }
  return clean
}

export function formatFieldText(text = '', rawField = ''): string {
  let out = text
  if (!out) return ''
  out = out.replace(/activityFlow\.([a-zA-Z]+)(?:\.([a-zA-Z]+))?/g, (full) => resolveFieldLabel(full))
  if (rawField && FIELD_LABELS[rawField]) {
    out = out.replace(new RegExp(rawField, 'g'), FIELD_LABELS[rawField])
  }
  for (const [key, label] of Object.entries(FIELD_LABELS)) {
    if (out.includes(key)) {
      out = out.replace(new RegExp(key, 'g'), label)
    }
  }
  return out.replace(/^\s*([^ ]+)\s+不能为空/, '$1不能为空')
}
