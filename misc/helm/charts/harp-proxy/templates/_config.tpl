{{/*
Fails rendering when the values still hold one of 0.14, or of a development version of 0.15, naming the value that
replaces it.
*/}}
{{- define "harp-proxy.checkRemovedValues" -}}
{{- $removed := list }}
{{- $removedIn := "was removed in 0.15" }}
{{- $development := "was a development value of 0.15" }}
{{- $moves := dict "endpoints" (list $removedIn "config.proxy.endpoints (serviceName: services.<endpoint name>.name)") "settings" (list $removedIn "config") "maxRequestBodySize" (list $development "config.proxy.max_request_body_size") "requestBodyBudget" (list $development "config.proxy.request_body_budget") }}
{{- range $key, $move := $moves }}
{{- if hasKey $.Values $key }}
{{- $removed = append $removed (printf "%s %s: use %s" $key (first $move) (last $move)) }}
{{- end }}
{{- end }}
{{- if hasKey .Values "harp" }}
{{- $harp := .Values.harp }}
{{- $known := 0 }}
{{- range $key, $move := dict "settings" (list $removedIn "config") "existingSecret" (list $development "configSecret") "container" (list $removedIn "container") }}
{{- if and (kindIs "map" $harp) (hasKey $harp $key) }}
{{- $removed = append $removed (printf "harp.%s %s: use %s" $key (first $move) (last $move)) }}
{{- $known = add1 $known }}
{{- end }}
{{- end }}
{{- if or (not (kindIs "map" $harp)) (ne (len $harp) $known) }}
{{- $removed = append $removed "harp was removed in 0.15: use config, configSecret and container" }}
{{- end }}
{{- end }}
{{- if and (kindIs "map" .Values.service) (hasKey .Values.service "port") }}
{{- $removed = append $removed "service.port was removed in 0.15: use config.dashboard.port" }}
{{- end }}
{{- with $removed }}
{{- fail (printf "values of an older chart (see the upgrade notes):\n%s" (join "\n" .)) }}
{{- end }}
{{- end }}

{{/*
A size of HARP's configuration in bytes: a number of bytes, or a number and a unit such as 32MiB or 300MB (case
ignored). Fails rendering on anything else. Takes (dict "value" <size> "where" <its path>).
*/}}
{{- define "harp-proxy.bytes" -}}
{{- $value := .value }}
{{- if or (kindIs "float64" $value) (kindIs "int64" $value) (kindIs "int" $value) }}
{{- int64 $value }}
{{- else }}
{{- $pattern := `^\s*([0-9]*\.?[0-9]+)\s*([a-zA-Z]*)\s*$` }}
{{- $units := dict "" 1.0 "b" 1.0 "kb" 1e3 "mb" 1e6 "gb" 1e9 "tb" 1e12 "pb" 1e15 "eb" 1e18 "kib" 1024.0 "mib" 1048576.0 "gib" 1073741824.0 "tib" 1099511627776.0 "pib" 1125899906842624.0 "eib" 1152921504606846976.0 }}
{{- $unit := regexReplaceAll $pattern (toString $value) "${2}" | lower }}
{{- if or (not (regexMatch $pattern (toString $value))) (not (hasKey $units $unit)) }}
{{- fail (printf "%s (%v) is not a size the chart can read: write a number of bytes, or a number and a unit such as 32MiB" .where $value) }}
{{- end }}
{{- mulf (float64 (regexReplaceAll $pattern (toString $value) "${1}")) (get $units $unit) | floor | int64 }}
{{- end }}
{{- end }}

{{/*
A Kubernetes quantity in bytes (512Mi, 0.5Gi, 537M, 536870912, 129e6). Fails rendering on anything else. Takes
(dict "value" <quantity> "where" <its path>).
*/}}
{{- define "harp-proxy.quantityBytes" -}}
{{- $value := .value }}
{{- if or (kindIs "float64" $value) (kindIs "int64" $value) (kindIs "int" $value) }}
{{- int64 $value }}
{{- else }}
{{- $pattern := `^([0-9]+\.?[0-9]*|\.[0-9]+)(Ki|Mi|Gi|Ti|Pi|Ei|k|M|G|T|P|E|m|[eE][0-9]+)?$` }}
{{- if not (regexMatch $pattern (toString $value)) }}
{{- fail (printf "%s (%v) is not a Kubernetes quantity the chart can read, such as 512Mi" .where $value) }}
{{- end }}
{{- $suffix := regexReplaceAll $pattern (toString $value) "${2}" }}
{{- $factor := get (dict "" 1.0 "Ki" 1024.0 "Mi" 1048576.0 "Gi" 1073741824.0 "Ti" 1099511627776.0 "Pi" 1125899906842624.0 "Ei" 1152921504606846976.0 "k" 1e3 "M" 1e6 "G" 1e9 "T" 1e12 "P" 1e15 "E" 1e18 "m" 1e-3) $suffix }}
{{- if regexMatch `^[eE]` $suffix }}
{{- $factor = 1.0 }}
{{- range until (atoi (substr 1 -1 $suffix)) }}
{{- $factor = mulf $factor 10 }}
{{- end }}
{{- end }}
{{- mulf (float64 (regexReplaceAll $pattern (toString $value) "${1}")) $factor | floor | int64 }}
{{- end }}
{{- end }}

{{/*
A port of HARP's configuration, a number or a string of digits, as a number. Takes (dict "value" <port> "where"
<its path>).
*/}}
{{- define "harp-proxy.port" -}}
{{- $port := .value }}
{{- if or (kindIs "float64" $port) (kindIs "int64" $port) (kindIs "int" $port) }}
{{- $port = int64 $port }}
{{- end }}
{{- $port = toString $port }}
{{- if or (not (regexMatch `^[0-9]+$` $port)) (lt (atoi $port) 1) (gt (atoi $port) 65535) }}
{{- fail (printf "%s (%v) is not a port" .where .value) }}
{{- end }}
{{- atoi $port }}
{{- end }}

{{/*
Fails rendering on a YAML merge key `<<` at any depth of a value: HARP's YAML loader would merge it, reading a value
other than the one the chart checked. Takes (dict "value" <value> "where" <its path>).
*/}}
{{- define "harp-proxy.checkMergeKeys" -}}
{{- if kindIs "map" .value }}
{{- range $key, $child := .value }}
{{- if eq $key "<<" }}
{{- fail (printf "%s: the YAML merge key \"<<\" is refused, as HARP would merge it: write the keys themselves" $.where) }}
{{- end }}
{{- include "harp-proxy.checkMergeKeys" (dict "value" $child "where" (printf "%s.%s" $.where $key)) }}
{{- end }}
{{- else if kindIs "slice" .value }}
{{- range $i, $child := .value }}
{{- include "harp-proxy.checkMergeKeys" (dict "value" $child "where" (printf "%s[%d]" $.where $i)) }}
{{- end }}
{{- end }}
{{- end }}

{{/*
What the chart reads from HARP's configuration (`config`), checked: the dashboard port, and each endpoint with its
port and Service. As JSON: `include "harp-proxy.layout" . | fromJson`.
*/}}
{{- define "harp-proxy.layout" -}}
{{- include "harp-proxy.checkRemovedValues" . }}
{{- $config := .Values.config | default dict }}
{{- if not (kindIs "map" $config) }}
{{- fail "config must be a mapping: HARP's configuration (harp.yaml)" }}
{{- end }}
{{- $proxy := $config.proxy | default dict }}
{{- if not (kindIs "map" $proxy) }}
{{- fail "config.proxy must be a mapping" }}
{{- end }}
{{- /* As the schema does, take only plain identifiers: HARP expands a top-level key holding `.`, `:` or `__` (proxy.endpoints) and its YAML loader merges `<<`. */}}
{{- $plainKey := `^[a-z][a-z0-9]*(_[a-z0-9]+)*$` }}
{{- range $where, $block := dict "config" $config "config.proxy" $proxy }}
{{- range $key, $_ := $block }}
{{- if not (regexMatch $plainKey $key) }}
{{- fail (printf "%s: the key %q is not a plain identifier (lowercase letters and digits, words joined by single underscores), which HARP would expand: write nested mappings" $where $key) }}
{{- end }}
{{- end }}
{{- end }}
{{- include "harp-proxy.checkMergeKeys" (dict "value" $config "where" "config") }}
{{- $dashboard := $config.dashboard | default dict }}
{{- $disabled := eq (toString (dig "enabled" true $dashboard)) "false" }}
{{- $arguments := (.Values.container | default dict).arguments | default list }}
{{- range $i, $argument := $arguments }}
{{- if or (eq $argument "--disable=dashboard") (and (eq $argument "--disable") (eq (slice $arguments (add1 $i) | first | default "") "dashboard")) }}
{{- $disabled = true }}
{{- end }}
{{- end }}
{{- if $disabled }}
{{- fail "the dashboard is disabled (config.dashboard.enabled, or --disable dashboard in container.arguments), but the chart needs the dashboard: its port serves the probes, and its Service the ingress and helm test" }}
{{- end }}
{{- $dashboardPort := include "harp-proxy.port" (dict "value" (dig "port" 4080 $dashboard) "where" "config.dashboard.port") | atoi }}
{{- $ports := dict (toString $dashboardPort) "the dashboard" }}
{{- $services := .Values.services | default dict }}
{{- /* Two Services of one name render, and Helm keeps the last: each name is taken once. */}}
{{- $serviceNames := dict (printf "%s-dashboard" (include "harp-proxy.fullname" .)) "the dashboard Service" }}
{{- if (.Values.postgresql | default dict).enabled }}
{{- $_ := set $serviceNames (include "harp-proxy.postgresql.fullname" .) "the bundled PostgreSQL Service" }}
{{- end }}
{{- $endpoints := list }}
{{- range $i, $endpoint := $proxy.endpoints | default list }}
{{- $where := printf "config.proxy.endpoints[%d]" $i }}
{{- if not (kindIs "map" $endpoint) }}
{{- fail (printf "%s must be a mapping" $where) }}
{{- end }}
{{- if not $endpoint.name }}
{{- fail (printf "%s has no name: the chart names its container port and its Service after it" $where) }}
{{- end }}
{{- $where = printf "%s (%s)" $where $endpoint.name }}
{{- if kindIs "invalid" $endpoint.port }}
{{- fail (printf "%s has no port: the chart opens a container port and a Service for each endpoint" $where) }}
{{- end }}
{{- $port := include "harp-proxy.port" (dict "value" $endpoint.port "where" (printf "the port of %s" $where)) | atoi }}
{{- with get $ports (toString $port) }}
{{- fail (printf "%s listens on port %d, as %s does" $where $port .) }}
{{- end }}
{{- $_ := set $ports (toString $port) $endpoint.name }}
{{- $service := get $services $endpoint.name | default dict }}
{{- $serviceName := $service.name | default (printf "%s-%s" (include "harp-proxy.fullname" $) $endpoint.name) }}
{{- $owner := printf "the Service of %s" $where }}
{{- with get $serviceNames $serviceName }}
{{- fail (printf "%s and %s are both named %s, and Helm would keep only one: set services.%s.name to another name" . $owner $serviceName $endpoint.name) }}
{{- end }}
{{- $_ := set $serviceNames $serviceName $owner }}
{{- $endpoints = append $endpoints (dict "name" $endpoint.name "port" $port "service" (dict "name" $serviceName "type" ($service.type | default "ClusterIP") "annotations" ($service.annotations | default dict))) }}
{{- end }}
{{- $names := list }}
{{- range $endpoints }}
{{- $names = append $names .name }}
{{- end }}
{{- range $name, $_ := $services }}
{{- if not (has $name $names) }}
{{- fail (printf "services.%s matches no endpoint of config.proxy.endpoints (%s)" $name (join ", " $names | default "none")) }}
{{- end }}
{{- end }}
{{- include "harp-proxy.checkRequestBodySizes" (dict "proxy" $proxy "resources" .Values.resources) }}
{{- dict "dashboardPort" $dashboardPort "endpoints" $endpoints | toJson }}
{{- end }}

{{/*
Fails rendering on request body sizes HARP would refuse, or that the memory limit cannot hold: twice each cap must
fit in the budget, and the memory limit must hold the budget plus 200Mi. Takes (dict "proxy" <config.proxy>
"resources" <resources>).
*/}}
{{- define "harp-proxy.checkRequestBodySizes" -}}
{{- $mi := 1048576 }}
{{- $proxy := .proxy }}
{{- $budget := 134217728 }}
{{- $budgetName := "the request body budget, HARP's default 128MiB" }}
{{- if not (kindIs "invalid" $proxy.request_body_budget) }}
{{- $budget = include "harp-proxy.bytes" (dict "value" $proxy.request_body_budget "where" "config.proxy.request_body_budget") | int64 }}
{{- $budgetName = printf "config.proxy.request_body_budget (%v)" $proxy.request_body_budget }}
{{- end }}
{{- $caps := list }}
{{- if hasKey $proxy "max_request_body_size" }}
{{- $caps = append $caps (dict "value" $proxy.max_request_body_size "where" "config.proxy.max_request_body_size") }}
{{- else }}
{{- $caps = append $caps (dict "value" "32MiB" "where" "config.proxy.max_request_body_size" "name" "config.proxy.max_request_body_size, HARP's default 32MiB") }}
{{- end }}
{{- range $i, $endpoint := $proxy.endpoints | default list }}
{{- if hasKey $endpoint "max_request_body_size" }}
{{- $caps = append $caps (dict "value" $endpoint.max_request_body_size "where" (printf "config.proxy.endpoints[%d].max_request_body_size" $i)) }}
{{- end }}
{{- end }}
{{- range $caps }}
{{- /* `unlimited` (any case, spaces around, as HARP reads it) or the proxy's null removes the cap: a body is then bounded by half the budget, which HARP checks as it arrives. An endpoint's null keeps the proxy's cap, the first of the list. */}}
{{- if and (not (kindIs "invalid" .value)) (ne (toString .value | trim | lower) "unlimited") }}
{{- $twice := mul (include "harp-proxy.bytes" . | int64) 2 }}
{{- if gt $twice $budget }}
{{- $needed := ternary (printf "%dMiB" (div $twice $mi)) (printf "%d bytes" $twice) (eq (mod $twice $mi) 0) }}
{{- fail (printf "twice %s exceeds %s: a request body is held about twice in memory, so HARP would refuse to start; raise config.proxy.request_body_budget to at least %s (and resources.limits.memory with it), or lower the cap" (.name | default (printf "%s (%v)" .where .value)) $budgetName $needed) }}
{{- end }}
{{- end }}
{{- end }}
{{- $memory := dig "limits" "memory" nil (.resources | default dict) }}
{{- if not (kindIs "invalid" $memory) }}
{{- $limit := include "harp-proxy.quantityBytes" (dict "value" $memory "where" "resources.limits.memory") | int64 }}
{{- $needed := add $budget (mul 200 $mi) }}
{{- if lt $limit $needed }}
{{- fail (printf "resources.limits.memory (%v) is under %s plus 200Mi for the rest of HARP: raise resources.limits.memory to at least %dMi, or lower config.proxy.request_body_budget" $memory $budgetName (div (add $needed (sub $mi 1)) $mi)) }}
{{- end }}
{{- end }}
{{- end }}
