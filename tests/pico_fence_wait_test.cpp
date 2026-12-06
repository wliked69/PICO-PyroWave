#include "PyroWaveFenceWait.h"

#include <cassert>
#include <initializer_list>

using namespace std::chrono_literals;
using p4pw::FencePollResult;
using p4pw::FenceWaitStatus;
using Milliseconds = std::chrono::milliseconds;

struct Step {
    Milliseconds requested;
    Milliseconds elapsed;
    FencePollResult sample;
};

static void Expect(std::uint64_t frame, std::initializer_list<Step> steps, FenceWaitStatus status,
                   Milliseconds expectedElapsed) {
    Milliseconds elapsed{0};
    auto step = steps.begin();
    const auto result = p4pw::WaitForFence(frame, [&] { return elapsed; }, [&](Milliseconds slice) {
        assert(step != steps.end()); // A terminal result must not wait again.
        assert(slice == step->requested);
        elapsed += step->elapsed;
        return (step++)->sample;
    });
    assert(step == steps.end()); // An incomplete fence must not exit early.
    assert(result.status == status);
    assert(result.elapsed == expectedElapsed);
}

static void CheckBudget(std::uint64_t frame, Milliseconds budget, bool completesAtDeadline) {
    Milliseconds elapsed{0};
    const auto result = p4pw::WaitForFence(frame, [&] { return elapsed; }, [&](Milliseconds slice) {
        assert(elapsed < budget);
        assert(slice == std::min(250ms, budget - elapsed));
        // Simulate one late CPU wake. The last slice must shrink; a slice counter is not a clock.
        const auto overshoot = elapsed == 0ms ? 17ms : 0ms;
        elapsed += slice + overshoot;
        const auto completed = completesAtDeadline && elapsed == budget ? frame : frame - 1;
        return FencePollResult{true, completed, true};
    });
    assert(result.status == (completesAtDeadline ? FenceWaitStatus::Complete : FenceWaitStatus::TimedOut));
    assert(result.elapsed == budget);
}

int main() {
    Expect(1, {{250ms, 2ms, {true, 1, true}}}, FenceWaitStatus::Complete, 2ms);

    // The reported cold-start failure pattern: two slice timeouts, then a healthy completion.
    Expect(1, {{250ms, 250ms, {true, 0, true}}, {250ms, 250ms, {true, 0, true}},
               {250ms, 184ms, {true, 1, true}}}, FenceWaitStatus::Complete, 684ms);
    // A completion can race WAIT_TIMEOUT, leaving an old auto-reset wake on the next frame.
    Expect(1, {{250ms, 250ms, {true, 1, true}}}, FenceWaitStatus::Complete, 250ms);
    Expect(2, {{250ms, 0ms, {true, 1, true}}, {250ms, 3ms, {true, 2, true}}}, FenceWaitStatus::Complete, 3ms);

    // Removal overrides an apparently complete fence even after an earlier healthy timeout.
    Expect(6, {{250ms, 250ms, {true, 5, true}}, {250ms, 10ms, {true, 6, false}}},
           FenceWaitStatus::DeviceLost, 260ms);
    Expect(1, {{250ms, 1ms, {true, UINT64_MAX, true}}}, FenceWaitStatus::DeviceLost, 1ms);
    Expect(1, {{250ms, 1ms, {false, 0, false}}}, FenceWaitStatus::WaitFailed, 1ms);

    CheckBudget(5, 10000ms, false);
    CheckBudget(6, 3000ms, false);
    CheckBudget(6, 3000ms, true);
}
