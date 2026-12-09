import { label, node, num, pill, table } from "./display.js";

const phaseName = {
    "module-ready": "Load build",
    "data-ready": "Generate consignments",
    computed: "Compute report",
    committed: "Commit result",
    presented: "Wait for two frames",
};

function section(title) {
    const block = node("section", "trace-section");
    block.append(node("h3", null, title));
    return block;
}

function measurements(values) {
    const list = node("dl", "trace-metrics");
    for (const metric of values) {
        const tile = node("div");
        tile.append(
            node("dt", null, metric.title),
            node("dd", null, num(metric.value, metric.unit, metric.unit === "B" ? 0 : 2)),
        );
        list.append(tile);
    }
    return list;
}

function stages(measurement) {
    const panel = section("Operation timeline");
    const duration = measurement.metrics.find(metric => metric.key === "elapsed").value;
    const progress = node("div", "trace-progress");
    progress.setAttribute("aria-hidden", "true");
    const rows = [];
    for (const phase of measurement.phases) {
        const labelText = phaseName[phase.until] || phase.until;
        const bar = node("span", null);
        bar.dataset.phase = phase.until;
        bar.style.width = (duration ? phase.duration / duration * 100 : 0) + "%";
        bar.title = labelText;
        progress.append(bar);
        rows.push([
            labelText, num(phase.offset, "ms"), num(phase.duration, "ms"), num(phase.blocking, "ms"),
        ]);
    }
    const frame = measurement.frames;
    const frameText = "Frame callbacks at " + num(frame.first, "ms")
        + " and " + num(frame.second, "ms") + " after start.";
    panel.append(progress, table(["Stage", "From start", "Duration", "Blocking tail"], rows));
    panel.append(node("p", "subtle", frameText));
    return panel;
}

function longTasks(measurement) {
    const panel = section("Main-thread tasks");
    if (!measurement.tasks.length) {
        const text = measurement.long_tasks_supported
            ? "No long tasks overlapped this operation."
            : "The browser did not provide long-task observations.";
        panel.append(node("p", "subtle", text));
        return panel;
    }
    const rows = measurement.tasks.map(task => {
        const context = node("div", "stat", task.context);
        if (task.touches_before || task.touches_after) {
            context.append(node("small", null, "Crosses a measurement boundary"));
        }
        return [
            context, num(task.offset, "ms"), num(task.duration, "ms"),
            num(task.overlap, "ms"), num(task.blocking, "ms"),
        ];
    });
    panel.append(table(["Context", "From start", "Duration", "Observed overlap", "Blocking tail"], rows));
    return panel;
}

function transfers(records) {
    const panel = section("Resource timing");
    if (!records.length) {
        panel.append(node("p", "subtle", "No resource timing records for the measured operation."));
        return panel;
    }
    const rows = records.map(item => {
        const request = node("div", "stat", item.path);
        request.append(node("small", null, item.initiator + " · " + item.protocol));
        const bytes = node("div", "stat", num(item.transfer, "B", 0));
        if (!item.transfer && item.delivery === "no-transfer") {
            bytes.append(node("small", null, "Body present, transfer not recorded"));
        }
        return [
            request, num(item.offset, "ms"), num(item.duration, "ms"),
            bytes, num(item.encoded, "B", 0), item.counted ? "Included" : "Outside window",
        ];
    });
    panel.append(table(["Request", "From start", "Duration", "Transfer", "Encoded", "Budget"], rows));
    return panel;
}

function properties(title, items) {
    const panel = section(title);
    const list = node("dl", "trace-properties");
    for (const [key, value] of items) {
        list.append(node("dt", null, key), node("dd", null, value ?? "—"));
    }
    panel.append(list);
    return panel;
}

function environment(measurement) {
    const settings = measurement.conditions;
    const network = settings.network;
    const settingsList = [
        ["Browser", settings.agent],
        ["Display", settings.width + " × " + settings.height + " @ " + settings.dpr],
        ["Visibility at measurement open", label(settings.visibility)],
        ["Locale", settings.language + " · " + settings.zone],
        ["Memory estimate", num(settings.memory, "GB")],
        ["Network estimate", network.type + " · " + num(network.rtt, "ms") + " · " + num(network.downlink, "Mb/s")],
    ];
    if (measurement.navigation) {
        settingsList.push(["Navigation", measurement.navigation.type]);
    }
    return properties("Recorded browser conditions", settingsList);
}

function visibilitySection(view) {
    const panel = section("Foreground visibility during measurement");
    if (!view) {
        panel.append(node("p", "subtle", "No visibility record was delivered with this sample."));
        return panel;
    }
    const head = node("div", "stat");
    head.append(pill(view.status));
    head.append(node("small", null,
        view.reason || "The tab stayed foreground-visible for the entire measurement window."));
    panel.append(head);
    if (view.losses && view.losses.length) {
        const rows = view.losses.map(loss => [
            num(loss.offset_start, "ms", 1),
            num(loss.offset_end, "ms", 1),
            num(loss.duration, "ms", 1),
            num(loss.start, "ms", 1) + "–" + num(loss.end, "ms", 1),
        ]);
        panel.append(table(
            ["Lost after start", "Returned after start", "Loss duration", "Measurement clock range"],
            rows,
        ));
    } else if (view.status === "unknown") {
        panel.append(node("p", "subtle",
            "This legacy observation has no visibility trace covering the full window, so it is marked unknown and cannot support a release decision."));
    } else if (view.status === "hidden") {
        panel.append(node("p", "subtle",
            "The measurement started while the page was hidden; the opening snapshot alone does not make this sample comparable."));
    }
    return panel;
}

function resultSummary(output, recipe) {
    return properties("Manifest output", [
        ["Requested", recipe.operation + " · " + recipe.region + " · " + recipe.order],
        ["Rows shown", num(output.shown, "", 0)],
        ["Total consignments", num(output.shipments, "", 0)],
        ["First reference", output.first || "—"],
        ["Last reference", output.last || "—"],
    ]);
}

export function renderSample(target, details) {
    const { ticket, scene, build, measurement } = details;
    const overview = node("div", "trace-overview");
    overview.append(
        node("p", null, scene.title + " · " + build.title + " · " + ticket.arm),
        pill(ticket.status),
    );
    if (details.outside_comparison) {
        overview.append(node("p", "subtle", label(details.outside_comparison)));
    }
    if (ticket.note) {
        overview.append(node("p", "subtle", ticket.note));
    }
    target.replaceChildren(overview);
    if (!measurement) {
        return;
    }
    target.append(
        measurements(measurement.metrics),
        visibilitySection(details.visibility),
        stages(measurement),
        longTasks(measurement),
        transfers(measurement.resources),
        resultSummary(measurement.output, details.recipe),
        environment(measurement),
    );
}
