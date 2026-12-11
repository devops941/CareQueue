import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '@/lib/api-client'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Badge } from '@/components/ui/Badge'
import {
  CalendarClock, Clock, Users, AlertTriangle, CheckCircle2,
  Plus, Trash2, Sparkles, Save, Coffee, ShieldAlert, ArrowRight,
  Upload, FileSpreadsheet, Download
} from 'lucide-react'
import {
  ResponsiveContainer, ComposedChart, Bar, Line, XAxis, YAxis,
  CartesianGrid, Tooltip, Legend
} from 'recharts'
import toast from 'react-hot-toast'

interface BreakWindow {
  start: string
  end: string
  label: string
}

interface SlotAssessment {
  time_window: string
  start_time: string
  end_time: string
  is_break: boolean
  break_label?: string
  active_minutes: number
  slot_capacity: number
  pre_booked: number
  walkins: number
  emergency_reserve: number
  total_arrivals: number
  carryover_queue_patients: number
  predicted_wait_minutes: number
  utilization_pct: number
  status: 'optimal' | 'moderate' | 'congested' | 'break'
}

interface TokenArrivalAdvice {
  token_number: number
  patient_label?: string
  category: 'pre_booked' | 'walk_in' | 'emergency'
  slot_window: string
  recommended_arrival_time: string
  estimated_consult_time: string
  predicted_wait_minutes: number
  recommended_wait_minutes: number
  status: 'optimal' | 'moderate' | 'congested' | 'overflow'
  overflow: boolean
}

interface BestArrivalWindow {
  time_window: string
  recommended_arrival: string
  predicted_wait_minutes: number
  available_headroom: number
  reason: string
}

interface PlannerAssessResponse {
  doctor_id?: string
  doctor_name: string
  target_date: string
  in_time: string
  out_time: string
  total_shift_minutes: number
  total_break_minutes: number
  effective_working_minutes: number
  max_patient_capacity: number
  total_demand: number
  pre_booked_count: number
  expected_walkins: number
  emergency_buffer_slots: number
  capacity_surplus_or_deficit: number
  deficit_minutes: number
  avg_predicted_wait_minutes: number
  peak_wait_minutes: number
  peak_window?: string
  best_arrival_windows: BestArrivalWindow[]
  slots: SlotAssessment[]
  token_schedule: TokenArrivalAdvice[]
  recommendations: string[]
  used_historical_walkin_pattern: boolean
  source_mode?: 'manual' | 'csv'
  uploaded_filename?: string
  csv_rows_parsed?: number
}

const getTomorrowISO = () => new Date(Date.now() + 86400000).toISOString().split('T')[0]

export default function AppointmentPlannerPage() {
  const user = JSON.parse(localStorage.getItem('cq_user') || '{}')
  const clinicId = user.clinic_id
  const queryClient = useQueryClient()

  const [doctorId, setDoctorId] = useState<string>('')
  const [doctorName, setDoctorName] = useState<string>('Consulting Physician')
  const [targetDate, setTargetDate] = useState<string>(getTomorrowISO())
  const [inTime, setInTime] = useState<string>('09:00')
  const [outTime, setOutTime] = useState<string>('17:00')
  const [avgConsult, setAvgConsult] = useState<string>('15')
  const [preBooked, setPreBooked] = useState<string>('')
  const [expectedWalkins, setExpectedWalkins] = useState<string>('')
  const [emergencySlots, setEmergencySlots] = useState<string>('')
  const [emergencyMinutes, setEmergencyMinutes] = useState<string>('')
  const [distribution, setDistribution] = useState<'morning_heavy' | 'uniform'>('morning_heavy')
  const [breaks, setBreaks] = useState<BreakWindow[]>([])

  const [assessment, setAssessment] = useState<PlannerAssessResponse | null>(null)
  const [activeTab, setActiveTab] = useState<'tokens' | 'slots'>('tokens')
  const [tokenFilter, setTokenFilter] = useState<'all' | 'pre_booked' | 'walk_in' | 'emergency'>('all')
  const [inputMode, setInputMode] = useState<'manual' | 'csv'>('csv')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)

  const { data: doctors = [] } = useQuery({
    queryKey: ['planner-doctors', clinicId],
    queryFn: async () => {
      const res = await apiClient.get(`/clinics/${clinicId}/doctors`)
      return res.data
    },
    enabled: !!clinicId,
  })

  const { data: savedPlans = [] } = useQuery({
    queryKey: ['planner-saved', clinicId],
    queryFn: async () => {
      const res = await apiClient.get(`/clinics/${clinicId}/planner/saved`)
      return res.data
    },
    enabled: !!clinicId,
  })

  // Auto-select first doctor if available
  useEffect(() => {
    if (doctors.length > 0 && !doctorId) {
      handleDoctorChange(doctors[0].id)
    }
  }, [doctors])

  const handleDoctorChange = async (selectedId: string) => {
    setDoctorId(selectedId)
    if (!selectedId) {
      setDoctorName('Consulting Physician')
      return
    }
    try {
      const res = await apiClient.get(`/clinics/${clinicId}/planner/doctor-defaults/${selectedId}`)
      const d = res.data
      setDoctorName(d.doctor_name || 'Doctor')
      if (d.in_time) setInTime(d.in_time)
      if (d.out_time) setOutTime(d.out_time)
      if (d.avg_consult_minutes) setAvgConsult(String(d.avg_consult_minutes))
      setBreaks(Array.isArray(d.breaks) ? d.breaks : [])
    } catch {
      const fallback = doctors.find((doc: any) => doc.id === selectedId)
      if (fallback) setDoctorName(fallback.full_name)
    }
  }

  const assessMutation = useMutation({
    mutationFn: async () => {
      const res = await apiClient.post(`/clinics/${clinicId}/planner/assess`, {
        doctor_id: doctorId || null,
        doctor_name: doctorName,
        target_date: targetDate,
        in_time: inTime,
        out_time: outTime,
        breaks,
        avg_consult_minutes: Number(avgConsult) || 10,
        pre_booked_count: Number(preBooked) || 0,
        expected_walkins: Number(expectedWalkins) || 0,
        emergency_buffer_slots: Number(emergencySlots) || 0,
        emergency_consult_minutes: Number(emergencyMinutes) || 15,
        pre_booking_distribution: distribution,
        slot_minutes: 30,
      })
      return res.data as PlannerAssessResponse
    },
    onSuccess: (data) => {
      setAssessment(data)
      toast.success('Schedule & arrival assessment generated!')
    },
    onError: (err: any) => {
      toast.error(err.response?.data?.detail || 'Failed to assess schedule')
    },
  })

  const assessCsvMutation = useMutation({
    mutationFn: async () => {
      if (!selectedFile) throw new Error('Please select a CSV or Excel file first')
      const fd = new FormData()
      fd.append('file', selectedFile)
      if (doctorId) fd.append('doctor_id', doctorId)
      fd.append('doctor_name', doctorName)
      fd.append('target_date', targetDate)
      fd.append('in_time', inTime)
      fd.append('out_time', outTime)
      fd.append('breaks_json', JSON.stringify(breaks))
      fd.append('avg_consult_minutes', String(Number(avgConsult) || 10))
      fd.append('expected_walkins', String(Number(expectedWalkins) || 0))
      fd.append('emergency_buffer_slots', String(Number(emergencySlots) || 0))
      fd.append('emergency_consult_minutes', String(Number(emergencyMinutes) || 15))
      const res = await apiClient.post(`/clinics/${clinicId}/planner/assess-csv`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      return res.data as PlannerAssessResponse
    },
    onSuccess: (data) => {
      setAssessment(data)
      toast.success(`Analyzed ${data.csv_rows_parsed || data.total_demand} appointments from CSV!`)
    },
    onError: (err: any) => {
      toast.error(err.response?.data?.detail || err.message || 'Failed to analyze CSV file')
    },
  })

  const downloadSampleCsv = async () => {
    try {
      const res = await apiClient.get(`/clinics/${clinicId}/planner/sample-csv`, { responseType: 'blob' })
      const url = URL.createObjectURL(res.data)
      const a = document.createElement('a')
      a.href = url
      a.download = 'tomorrow_appointments_sample.csv'
      a.click()
      URL.revokeObjectURL(url)
    } catch {
      toast.error('Could not download sample CSV')
    }
  }

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!assessment) return
      await apiClient.post(`/clinics/${clinicId}/planner/save`, {
        plan_name: `${assessment.doctor_name} (${assessment.target_date})`,
        request: {
          doctor_id: doctorId || null,
          doctor_name: doctorName,
          target_date: targetDate,
          in_time: inTime,
          out_time: outTime,
          breaks,
          avg_consult_minutes: Number(avgConsult) || 15,
          pre_booked_count: Number(preBooked) || 0,
          expected_walkins: Number(expectedWalkins) || 0,
          emergency_buffer_slots: Number(emergencySlots) || 0,
          emergency_consult_minutes: Number(emergencyMinutes) || 15,
          pre_booking_distribution: distribution,
          slot_minutes: 30,
        },
        assessment,
      })
    },
    onSuccess: () => {
      toast.success('Arrival plan saved!')
      queryClient.invalidateQueries({ queryKey: ['planner-saved', clinicId] })
    },
    onError: () => toast.error('Could not save plan'),
  })

  const deletePlanMutation = useMutation({
    mutationFn: async (planId: string) => {
      await apiClient.delete(`/clinics/${clinicId}/planner/saved/${planId}`)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['planner-saved', clinicId] })
      toast.success('Saved plan removed')
    },
  })

  const addBreak = () => setBreaks([...breaks, { start: '11:15', end: '11:30', label: 'Tea Break' }])
  const removeBreak = (idx: number) => setBreaks(breaks.filter((_, i) => i !== idx))
  const updateBreak = (idx: number, field: keyof BreakWindow, val: string) => {
    setBreaks(breaks.map((b, i) => (i === idx ? { ...b, [field]: val } : b)))
  }

  const totalDemand = (Number(preBooked) || 0) + (Number(expectedWalkins) || 0) + (Number(emergencySlots) || 0)

  const filteredTokens = (assessment?.token_schedule || []).filter(
    (t) => tokenFilter === 'all' || t.category === tokenFilter
  )

  const statusBadge = (status: string) => {
    if (status === 'optimal') return <Badge variant="success">Optimal</Badge>
    if (status === 'moderate') return <Badge variant="warning">Moderate</Badge>
    if (status === 'congested') return <Badge variant="danger">Congested</Badge>
    if (status === 'overflow') return <Badge variant="danger">Shift Overflow</Badge>
    return <Badge variant="neutral">Break</Badge>
  }

  return (
    <div className="w-full space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold text-slate-900 tracking-tight">
              Appointment &amp; Arrival Time Advisor
            </h1>
            <Badge variant="info">Proactive Planner</Badge>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Plan tomorrow&apos;s doctor capacity across pre-bookings, sudden walk-ins, emergency buffers &amp; breaks to recommend ideal patient arrival windows.
          </p>
        </div>

        {assessment && (
          <Button
            variant="secondary"
            onClick={() => saveMutation.mutate()}
            loading={saveMutation.isPending}
            className="inline-flex items-center gap-1.5 border-slate-200 self-start sm:self-auto"
          >
            <Save className="w-4 h-4 text-sky-600" />
            <span>Save Assessment Plan</span>
          </Button>
        )}
      </div>

      {/* Configuration Panel */}
      <Card
        title="Tomorrow's Shift, Break & Patient Load Setup"
        subtitle="Upload an appointment CSV/Excel or enter patient counts to assess tomorrow's flow"
        headerAction={
          <div className="flex gap-1 bg-slate-100 rounded-xl p-1 border border-slate-200">
            <button
              type="button"
              onClick={() => setInputMode('csv')}
              className={`px-3 py-1 text-xs font-semibold rounded-lg cursor-pointer inline-flex items-center gap-1.5 ${
                inputMode === 'csv' ? 'bg-white text-sky-600 shadow-xs' : 'text-slate-600'
              }`}
            >
              <Upload className="w-3.5 h-3.5" />
              <span>Upload CSV / XLSX</span>
            </button>
            <button
              type="button"
              onClick={() => setInputMode('manual')}
              className={`px-3 py-1 text-xs font-semibold rounded-lg cursor-pointer ${
                inputMode === 'manual' ? 'bg-white text-sky-600 shadow-xs' : 'text-slate-600'
              }`}
            >
              Manual Counts
            </button>
          </div>
        }
        className="border-slate-200 shadow-sm"
      >
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
              Consulting Doctor
            </label>
            <select
              value={doctorId}
              onChange={(e) => handleDoctorChange(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium bg-white focus:ring-2 focus:ring-sky-500 focus:outline-none"
            >
              <option value="">Custom / General Physician</option>
              {doctors.map((d: any) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.specialization})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
              Target Date
            </label>
            <input
              type="date"
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium focus:ring-2 focus:ring-sky-500 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
                Doctor In-Time
              </label>
              <input
                type="time"
                value={inTime}
                onChange={(e) => setInTime(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium focus:ring-2 focus:ring-sky-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
                Doctor Out-Time
              </label>
              <input
                type="time"
                value={outTime}
                onChange={(e) => setOutTime(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium focus:ring-2 focus:ring-sky-500 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
              Avg Consult Time (Min)
            </label>
            <input
              type="number"
              min={1}
              max={120}
              placeholder="e.g. 15"
              value={avgConsult}
              onChange={(e) => setAvgConsult(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium focus:ring-2 focus:ring-sky-500 focus:outline-none"
            />
          </div>
        </div>

        {/* CSV Upload OR Manual Demand Mix */}
        {inputMode === 'csv' ? (
          <div className="mt-4 pt-4 border-t border-slate-100 space-y-4">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 p-4 rounded-2xl border-2 border-dashed border-sky-200 bg-sky-50/40">
              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-xl bg-sky-100 text-sky-600 flex items-center justify-center shrink-0">
                  <FileSpreadsheet className="w-5 h-5" />
                </div>
                <div>
                  <p className="text-sm font-bold text-slate-900">
                    Upload Tomorrow&apos;s Appointment Schedule (CSV or XLSX)
                  </p>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Required column: <code className="bg-white px-1 py-0.5 rounded border border-slate-200">appointment_time</code> (e.g. 09:15). Optional: <code className="bg-white px-1 py-0.5 rounded border border-slate-200">patient_token</code>, <code className="bg-white px-1 py-0.5 rounded border border-slate-200">visit_type</code>, <code className="bg-white px-1 py-0.5 rounded border border-slate-200">consult_minutes</code>.
                  </p>
                  {selectedFile && (
                    <p className="text-xs font-bold text-emerald-700 mt-1.5">
                      Selected: {selectedFile.name} ({Math.round(selectedFile.size / 1024)} KB)
                    </p>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={downloadSampleCsv}
                  className="inline-flex items-center gap-1.5 border-slate-200 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5 text-sky-600" />
                  <span>Sample CSV</span>
                </Button>
                <label className="px-3.5 py-2 rounded-xl bg-white border border-sky-300 text-sky-700 text-xs font-bold hover:bg-sky-50 cursor-pointer inline-flex items-center gap-1.5 shadow-xs">
                  <Upload className="w-3.5 h-3.5" />
                  <span>{selectedFile ? 'Change File' : 'Choose CSV / XLSX'}</span>
                  <input
                    type="file"
                    accept=".csv,.xlsx,.xls"
                    className="hidden"
                    onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                  />
                </label>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-bold text-emerald-700 uppercase tracking-wider mb-1.5">
                  Extra Expected Walk-ins (Buffer)
                </label>
                <input
                  type="number"
                  min={0}
                  placeholder="e.g. 8"
                  value={expectedWalkins}
                  onChange={(e) => setExpectedWalkins(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-emerald-200 bg-emerald-50/40 text-sm font-bold text-slate-900 placeholder:font-normal placeholder:text-slate-400 focus:ring-2 focus:ring-emerald-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-rose-700 uppercase tracking-wider mb-1.5">
                  Extra Emergency Reserve Slots
                </label>
                <input
                  type="number"
                  min={0}
                  placeholder="e.g. 2"
                  value={emergencySlots}
                  onChange={(e) => setEmergencySlots(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-rose-200 bg-rose-50/40 text-sm font-bold text-slate-900 placeholder:font-normal placeholder:text-slate-400 focus:ring-2 focus:ring-rose-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
                  Emergency Duration (Min)
                </label>
                <input
                  type="number"
                  min={5}
                  placeholder="e.g. 15"
                  value={emergencyMinutes}
                  onChange={(e) => setEmergencyMinutes(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium placeholder:text-slate-400 focus:ring-2 focus:ring-sky-500 focus:outline-none"
                />
              </div>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4 mt-4 pt-4 border-t border-slate-100">
            <div>
              <label className="block text-xs font-bold text-sky-700 uppercase tracking-wider mb-1.5">
                Pre-Booked Patients
              </label>
              <input
                type="number"
                min={0}
                placeholder="e.g. 30"
                value={preBooked}
                onChange={(e) => setPreBooked(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-sky-200 bg-sky-50/40 text-sm font-bold text-slate-900 placeholder:font-normal placeholder:text-slate-400 focus:ring-2 focus:ring-sky-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-emerald-700 uppercase tracking-wider mb-1.5">
                Expected Sudden Walk-ins
              </label>
              <input
                type="number"
                min={0}
                placeholder="e.g. 8"
                value={expectedWalkins}
                onChange={(e) => setExpectedWalkins(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-emerald-200 bg-emerald-50/40 text-sm font-bold text-slate-900 placeholder:font-normal placeholder:text-slate-400 focus:ring-2 focus:ring-emerald-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-rose-700 uppercase tracking-wider mb-1.5">
                Emergency Buffer Slots
              </label>
              <input
                type="number"
                min={0}
                placeholder="e.g. 2"
                value={emergencySlots}
                onChange={(e) => setEmergencySlots(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-rose-200 bg-rose-50/40 text-sm font-bold text-slate-900 placeholder:font-normal placeholder:text-slate-400 focus:ring-2 focus:ring-rose-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
                Emergency Duration (Min)
              </label>
              <input
                type="number"
                min={5}
                placeholder="e.g. 15"
                value={emergencyMinutes}
                onChange={(e) => setEmergencyMinutes(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium placeholder:text-slate-400 focus:ring-2 focus:ring-sky-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-500 uppercase tracking-wider mb-1.5">
                Booking Spread
              </label>
              <select
                value={distribution}
                onChange={(e) => setDistribution(e.target.value as 'morning_heavy' | 'uniform')}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm font-medium bg-white focus:ring-2 focus:ring-sky-500 focus:outline-none"
              >
                <option value="morning_heavy">Morning-Heavy (Typical OPD)</option>
                <option value="uniform">Uniformly Spread</option>
              </select>
            </div>
          </div>
        )}

        {/* Breaks Section */}
        <div className="mt-4 pt-4 border-t border-slate-100">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-bold text-slate-500 uppercase tracking-wider flex items-center gap-1.5">
              <Coffee className="w-3.5 h-3.5 text-amber-600" />
              Doctor Break Windows
            </span>
            <button
              type="button"
              onClick={addBreak}
              className="text-xs font-semibold text-sky-600 hover:text-sky-700 inline-flex items-center gap-1 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" /> Add Break
            </button>
          </div>

          <div className="flex flex-wrap gap-3">
            {breaks.map((b, idx) => (
              <div
                key={idx}
                className="flex items-center gap-2 bg-slate-50 border border-slate-200 rounded-xl px-3 py-1.5"
              >
                <input
                  type="text"
                  value={b.label}
                  onChange={(e) => updateBreak(idx, 'label', e.target.value)}
                  className="w-24 text-xs font-semibold text-slate-700 bg-transparent border-b border-transparent focus:border-sky-400 focus:outline-none"
                  placeholder="Label"
                />
                <input
                  type="time"
                  value={b.start}
                  onChange={(e) => updateBreak(idx, 'start', e.target.value)}
                  className="text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-lg px-1.5 py-1"
                />
                <span className="text-xs text-slate-400">to</span>
                <input
                  type="time"
                  value={b.end}
                  onChange={(e) => updateBreak(idx, 'end', e.target.value)}
                  className="text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-lg px-1.5 py-1"
                />
                <button
                  type="button"
                  onClick={() => removeBreak(idx)}
                  className="text-slate-400 hover:text-rose-600 cursor-pointer"
                  title="Remove break"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
            {breaks.length === 0 && (
              <span className="text-xs text-slate-400 italic">No breaks configured for this shift.</span>
            )}
          </div>
        </div>

        <div className="mt-5 pt-4 border-t border-slate-100 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3 text-xs">
            {inputMode === 'csv' ? (
              <span className="px-3 py-1.5 rounded-lg bg-slate-100 font-bold text-slate-700">
                CSV Mode: <span className="text-sky-600">{selectedFile ? selectedFile.name : 'No file selected'}</span>
                {(Number(expectedWalkins) > 0 || Number(emergencySlots) > 0) && (
                  <span className="text-slate-500 font-medium"> (+{expectedWalkins} walk-in, +{emergencySlots} emergency buffer)</span>
                )}
              </span>
            ) : (
              <>
                <span className="px-3 py-1.5 rounded-lg bg-slate-100 font-bold text-slate-700">
                  Total Expected Demand: <span className="text-sky-600">{totalDemand} Patients</span>
                </span>
                <span className="text-slate-400 hidden sm:inline">
                  ({preBooked} Pre-booked + {expectedWalkins} Walk-in + {emergencySlots} Emergency)
                </span>
              </>
            )}
          </div>

          <Button
            onClick={() => (inputMode === 'csv' ? assessCsvMutation.mutate() : assessMutation.mutate())}
            loading={inputMode === 'csv' ? assessCsvMutation.isPending : assessMutation.isPending}
            disabled={inputMode === 'csv' && !selectedFile}
            className="inline-flex items-center gap-2 cursor-pointer"
          >
            <Sparkles className="w-4 h-4" />
            <span>{inputMode === 'csv' ? 'Analyze CSV & Recommend Arrival Times' : "Assess Tomorrow's Flow & Arrival Times"}</span>
          </Button>
        </div>
      </Card>

      {/* Assessment Results */}
      {assessment ? (
        <>
          {/* KPI Summary Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <Card className="border-slate-200 shadow-sm">
              <p className="text-xs font-bold text-slate-400 uppercase tracking-wider">Effective Doctor Time</p>
              <p className="text-2xl font-extrabold text-slate-900 mt-1">
                {Math.floor(assessment.effective_working_minutes / 60)}h {assessment.effective_working_minutes % 60}m
              </p>
              <p className="text-xs text-slate-500 mt-1">
                {assessment.effective_working_minutes} active mins ({assessment.total_break_minutes}m break excluded)
              </p>
            </Card>

            <Card className="border-slate-200 shadow-sm">
              <p className="text-xs font-bold text-slate-400 uppercase tracking-wider">Capacity vs. Demand</p>
              <div className="flex items-baseline gap-2 mt-1">
                <p className="text-2xl font-extrabold text-slate-900">
                  {assessment.total_demand} / {assessment.max_patient_capacity}
                </p>
                {assessment.capacity_surplus_or_deficit >= 0 ? (
                  <Badge variant="success">+{assessment.capacity_surplus_or_deficit} Buffer</Badge>
                ) : (
                  <Badge variant="danger">Overbooked by {Math.abs(assessment.capacity_surplus_or_deficit)}</Badge>
                )}
              </div>
              <p className="text-xs text-slate-500 mt-1">
                {assessment.deficit_minutes > 0
                  ? `${assessment.deficit_minutes} mins capacity deficit`
                  : 'Fits within scheduled shift hours'}
              </p>
            </Card>

            <Card className="border-slate-200 shadow-sm">
              <p className="text-xs font-bold text-slate-400 uppercase tracking-wider">Predicted Queue Wait</p>
              <p className="text-2xl font-extrabold text-slate-900 mt-1">
                {assessment.avg_predicted_wait_minutes} <span className="text-sm font-semibold text-slate-500">min avg</span>
              </p>
              <p className="text-xs text-rose-600 font-semibold mt-1">
                Peak: {assessment.peak_wait_minutes}m ({assessment.peak_window || 'N/A'})
              </p>
            </Card>

            <Card className="border-emerald-200 bg-emerald-50/30 shadow-sm">
              <p className="text-xs font-bold text-emerald-700 uppercase tracking-wider">Best Time to Arrive Next</p>
              <p className="text-2xl font-extrabold text-emerald-900 mt-1">
                {assessment.best_arrival_windows[0]?.recommended_arrival || 'N/A'}
              </p>
              <p className="text-xs text-emerald-700 font-medium mt-1">
                Window: {assessment.best_arrival_windows[0]?.time_window} (~{assessment.best_arrival_windows[0]?.predicted_wait_minutes}m wait)
              </p>
            </Card>
          </div>

          {/* Best Arrival Windows & Recommendations */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card title="Top Recommended Arrival Windows" subtitle="Guide new bookings or walk-ins here" className="border-slate-200 shadow-sm">
              <div className="space-y-3">
                {assessment.best_arrival_windows.map((win, idx) => (
                  <div
                    key={idx}
                    className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/40 flex items-center justify-between"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="w-5 h-5 rounded-full bg-emerald-600 text-white text-[10px] font-bold flex items-center justify-center">
                          {idx + 1}
                        </span>
                        <span className="text-xs font-bold text-slate-900">{win.time_window}</span>
                      </div>
                      <p className="text-[11px] text-slate-600 mt-1">
                        Arrive by <strong>{win.recommended_arrival}</strong> · {win.reason}
                      </p>
                    </div>
                    <Badge variant="success">{win.predicted_wait_minutes}m</Badge>
                  </div>
                ))}
              </div>
            </Card>

            <div className="lg:col-span-2">
              <Card
                title="Operational Assessment & Action Plan"
                subtitle={
                  assessment.used_historical_walkin_pattern
                    ? 'Calibrated using your clinic historical walk-in arrival curve'
                    : 'Using standard OPD surge curve (upload historical visits to personalize further)'
                }
                className="border-slate-200 shadow-sm h-full"
              >
                <div className="space-y-2.5">
                  {assessment.recommendations.map((rec, i) => {
                    const isAlert = rec.includes('Deficit') || rec.includes('Congestion')
                    return (
                      <div
                        key={i}
                        className={`p-3 rounded-xl border flex items-start gap-2.5 text-xs leading-relaxed ${
                          isAlert
                            ? 'bg-amber-50/70 border-amber-200 text-amber-900'
                            : 'bg-sky-50/60 border-sky-200 text-slate-800'
                        }`}
                      >
                        {isAlert ? (
                          <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                        ) : (
                          <CheckCircle2 className="w-4 h-4 text-sky-600 shrink-0 mt-0.5" />
                        )}
                        <span>{rec}</span>
                      </div>
                    )
                  })}
                </div>
              </Card>
            </div>
          </div>

          {/* Slot Load & Predicted Wait Chart */}
          <Card
            title="Hourly / 30-Min Slot Load & Predicted Wait Curve"
            subtitle="Visualizing pre-booked appointments, sudden walk-ins, emergency reserves, and queue carryover"
            className="border-slate-200 shadow-sm"
          >
            <div className="h-72 w-full pt-2">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={assessment.slots} margin={{ top: 10, right: 20, left: -10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#F1F5F9" />
                  <XAxis dataKey="start_time" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis yAxisId="left" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11, fill: '#F59E0B' }} unit="m" />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0F172A', borderRadius: '12px', border: 'none', color: '#FFF', fontSize: '12px' }}
                  />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <Bar yAxisId="left" dataKey="pre_booked" stackId="a" name="Pre-Booked" fill="#0284c7" radius={[0, 0, 0, 0]} />
                  <Bar yAxisId="left" dataKey="walkins" stackId="a" name="Walk-ins" fill="#10b981" radius={[0, 0, 0, 0]} />
                  <Bar yAxisId="left" dataKey="emergency_reserve" stackId="a" name="Emergency Reserve" fill="#f43f5e" radius={[4, 4, 0, 0]} />
                  <Line
                    yAxisId="right"
                    type="monotone"
                    dataKey="predicted_wait_minutes"
                    name="Predicted Wait (min)"
                    stroke="#f59e0b"
                    strokeWidth={2.5}
                    dot={{ r: 3 }}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </Card>

          {/* Token-by-Token & Slot Breakdown Tables */}
          <Card
            title="Patient Arrival Schedule & Slot Matrix"
            subtitle="Exact recommended arrival time per token to minimize clinic waiting room crowding"
            headerAction={
              <div className="flex gap-1 bg-slate-100 rounded-xl p-1 border border-slate-200">
                <button
                  onClick={() => setActiveTab('tokens')}
                  className={`px-3 py-1 text-xs font-semibold rounded-lg cursor-pointer ${
                    activeTab === 'tokens' ? 'bg-white text-sky-600 shadow-xs' : 'text-slate-600'
                  }`}
                >
                  Token Arrival Guide ({assessment.token_schedule.length})
                </button>
                <button
                  onClick={() => setActiveTab('slots')}
                  className={`px-3 py-1 text-xs font-semibold rounded-lg cursor-pointer ${
                    activeTab === 'slots' ? 'bg-white text-sky-600 shadow-xs' : 'text-slate-600'
                  }`}
                >
                  Time-Slot Matrix ({assessment.slots.length})
                </button>
              </div>
            }
            className="border-slate-200 shadow-sm"
          >
            {activeTab === 'tokens' ? (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  {(['all', 'pre_booked', 'walk_in', 'emergency'] as const).map((cat) => (
                    <button
                      key={cat}
                      onClick={() => setTokenFilter(cat)}
                      className={`px-3 py-1 rounded-full text-xs font-semibold border cursor-pointer ${
                        tokenFilter === cat
                          ? 'bg-sky-600 text-white border-sky-600'
                          : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
                      }`}
                    >
                      {cat === 'all' ? 'All Tokens' : cat.replace('_', ' ').toUpperCase()}
                    </button>
                  ))}
                </div>

                <div className="overflow-x-auto max-h-[420px]">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                      <tr>
                        <th className="py-2.5 px-3">Token #</th>
                        <th className="py-2.5 px-3">Category</th>
                        <th className="py-2.5 px-3">Assigned Slot</th>
                        <th className="py-2.5 px-3 text-sky-700">Recommended Arrival</th>
                        <th className="py-2.5 px-3">Est. Consult Turn</th>
                        <th className="py-2.5 px-3">Wait (If Advised)</th>
                        <th className="py-2.5 px-3">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {filteredTokens.map((t) => (
                        <tr key={t.token_number} className="hover:bg-slate-50/80">
                          <td className="py-2.5 px-3 font-bold text-slate-900">
                            #{t.token_number}
                            {t.patient_label && (
                              <span className="ml-1.5 text-[11px] font-semibold text-slate-500">({t.patient_label})</span>
                            )}
                          </td>
                          <td className="py-2.5 px-3">
                            <span
                              className={`px-2 py-0.5 rounded-md font-semibold text-[11px] ${
                                t.category === 'emergency'
                                  ? 'bg-rose-50 text-rose-700'
                                  : t.category === 'walk_in'
                                  ? 'bg-emerald-50 text-emerald-700'
                                  : 'bg-sky-50 text-sky-700'
                              }`}
                            >
                              {t.category.replace('_', ' ')}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 text-slate-600">{t.slot_window}</td>
                          <td className="py-2.5 px-3 font-extrabold text-sky-700">{t.recommended_arrival_time}</td>
                          <td className="py-2.5 px-3 font-semibold text-slate-800">{t.estimated_consult_time}</td>
                          <td className="py-2.5 px-3 text-slate-600">~{t.recommended_wait_minutes} min</td>
                          <td className="py-2.5 px-3">{statusBadge(t.status)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                    <tr>
                      <th className="py-2.5 px-3">Time Window</th>
                      <th className="py-2.5 px-3">Capacity</th>
                      <th className="py-2.5 px-3">Pre-Booked</th>
                      <th className="py-2.5 px-3">Walk-ins</th>
                      <th className="py-2.5 px-3">Emergency</th>
                      <th className="py-2.5 px-3">Carryover Queue</th>
                      <th className="py-2.5 px-3">Predicted Wait</th>
                      <th className="py-2.5 px-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {assessment.slots.map((s, idx) => (
                      <tr key={idx} className={s.is_break ? 'bg-amber-50/50' : 'hover:bg-slate-50/80'}>
                        <td className="py-2.5 px-3 font-bold text-slate-800">
                          {s.time_window} {s.is_break ? `(${s.break_label})` : ''}
                        </td>
                        <td className="py-2.5 px-3 text-slate-600">{s.is_break ? '0 (Break)' : `${s.slot_capacity} pts`}</td>
                        <td className="py-2.5 px-3 font-semibold text-sky-700">{s.pre_booked}</td>
                        <td className="py-2.5 px-3 font-semibold text-emerald-700">{s.walkins}</td>
                        <td className="py-2.5 px-3 font-semibold text-rose-700">{s.emergency_reserve}</td>
                        <td className="py-2.5 px-3 text-slate-600">{s.carryover_queue_patients} pts</td>
                        <td className="py-2.5 px-3 font-bold text-slate-900">{s.predicted_wait_minutes} min</td>
                        <td className="py-2.5 px-3">{statusBadge(s.status)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      ) : (
        <Card className="border-dashed border-slate-300 bg-slate-50/40 text-center py-12">
          <CalendarClock className="w-10 h-10 text-sky-500 mx-auto mb-3" />
          <h3 className="text-base font-bold text-slate-900">Ready to Assess Tomorrow&apos;s Clinic Flow</h3>
          <p className="text-xs text-slate-500 mt-1 max-w-md mx-auto">
            Set your doctor&apos;s in/out times, breaks, pre-booked count (e.g. 30), sudden walk-ins, and emergency buffer above, then click <strong>Assess Tomorrow&apos;s Flow &amp; Arrival Times</strong>.
          </p>
        </Card>
      )}

      {/* Saved Plans */}
      {savedPlans.length > 0 && (
        <Card title="Saved Daily Arrival Plans" className="border-slate-200 shadow-sm">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {savedPlans.map((p: any) => (
              <div
                key={p.id}
                className="p-3.5 rounded-xl border border-slate-200 bg-white flex items-center justify-between gap-3"
              >
                <div
                  className="cursor-pointer flex-1"
                  onClick={() => {
                    if (p.assessment) setAssessment(p.assessment)
                    toast.success(`Loaded plan: ${p.plan_name}`)
                  }}
                >
                  <p className="text-xs font-bold text-slate-900">{p.plan_name}</p>
                  <p className="text-[11px] text-slate-500 mt-0.5">
                    Demand: {p.total_demand} / Cap: {p.max_patient_capacity} · Avg Wait: {p.avg_predicted_wait_minutes}m
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => deletePlanMutation.mutate(p.id)}
                  className="text-slate-400 hover:text-rose-600 cursor-pointer p-1"
                  title="Delete saved plan"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
