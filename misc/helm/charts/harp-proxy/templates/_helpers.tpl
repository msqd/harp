{{/*
Expand the name of the chart.
*/}}
{{- define "harp-proxy.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "harp-proxy.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "harp-proxy.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "harp-proxy.labels" -}}
helm.sh/chart: {{ include "harp-proxy.chart" . }}
{{ include "harp-proxy.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "harp-proxy.selectorLabels" -}}
app.kubernetes.io/name: {{ include "harp-proxy.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Selector labels of the `helm test` pod. Its name differs from HARP's, so the HARP NetworkPolicy does not select it.
*/}}
{{- define "harp-proxy.test.selectorLabels" -}}
app.kubernetes.io/name: {{ include "harp-proxy.name" . }}-test
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: test
{{- end }}

{{/*
Labels of the `helm test` pod.
*/}}
{{- define "harp-proxy.test.labels" -}}
helm.sh/chart: {{ include "harp-proxy.chart" . }}
{{ include "harp-proxy.test.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "harp-proxy.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "harp-proxy.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
Name of the bundled PostgreSQL's StatefulSet, Service and Secret. At most 52 characters: the StatefulSet controller
appends an 11-character hash to it in a 63-character label. Always ends in "-database", a suffix the Bitnami
subchart of HARP 0.14 and earlier never gave by default (its names are "<release>-postgresql", or the release name
when it contains "postgresql"): with default naming and any realistic release name, an upgrade from it neither adopts
nor rewrites that subchart's Secret, Service, StatefulSet or volume. It collides only when an old name was made to
equal this one: a release name containing "postgresql" and ending in "-database" that this rule reproduces (HARP's
fullname cut to 43 characters, a trailing "-" dropped, plus "-database"), or "postgresql.fullnameOverride" or
"nameOverride" set to it.
*/}}
{{- define "harp-proxy.postgresql.fullname" -}}
{{- printf "%s-database" (include "harp-proxy.fullname" . | trunc 43 | trimSuffix "-") }}
{{- end }}

{{/*
Selector labels of the bundled PostgreSQL. Its name differs from HARP's, so no HARP Service selects its pod.
*/}}
{{- define "harp-proxy.postgresql.selectorLabels" -}}
app.kubernetes.io/name: {{ include "harp-proxy.name" . }}-postgresql
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: database
{{- end }}

{{/*
Labels of the bundled PostgreSQL.
*/}}
{{- define "harp-proxy.postgresql.labels" -}}
helm.sh/chart: {{ include "harp-proxy.chart" . }}
{{ include "harp-proxy.postgresql.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Reference to the bundled PostgreSQL's password: the existing Secret given in values, else the chart's own.
*/}}
{{- define "harp-proxy.postgresql.passwordSecretKeyRef" -}}
{{- with .Values.postgresql.auth }}
name: {{ .existingSecret | default (include "harp-proxy.postgresql.fullname" $) }}
key: {{ ternary .existingSecretPasswordKey "password" (ne .existingSecret "") }}
{{- end }}
{{- end }}

{{/*
The image of the bundled PostgreSQL, pinned by tag and digest.
*/}}
{{- define "harp-proxy.postgresql.image" -}}
{{- with .Values.postgresql.image }}
{{- printf "%s:%s@%s" .repository .tag .digest }}
{{- end }}
{{- end }}
