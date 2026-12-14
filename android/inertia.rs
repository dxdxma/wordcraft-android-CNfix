//! Single-finger momentum in logical screen points, before the user's scroll multiplier.
#[derive(Default)]
pub(crate) struct Motion {
    samples: std::collections::VecDeque<(f64, f32, f32)>,
    velocity: (f32, f32),
    time: f64,
}

impl Motion {
    pub fn moving(&self) -> bool {
        self.velocity != (0.0, 0.0)
    }

    pub fn begin(&mut self, time: f64, x: f32, y: f32) {
        self.samples.clear();
        self.velocity = (0.0, 0.0);
        self.record(time, x, y);
    }

    pub fn record(&mut self, time: f64, x: f32, y: f32) {
        // Android can deliver several positions in one rendered frame.
        if self.samples.back().is_some_and(|p| p.0 == time) {
            self.samples.pop_back();
        }
        while self.samples.front().is_some_and(|p| time - p.0 > 0.11) {
            self.samples.pop_front();
        }
        self.samples.push_back((time, x, y));
    }

    pub fn lift(&mut self, now: f64) {
        self.velocity = (0.0, 0.0);
        let (Some(&(a, x, y)), Some(&(b, u, v))) = (self.samples.front(), self.samples.back()) else { return };
        self.samples.clear();
        if !(0.0..=0.06).contains(&(now - b)) || b <= a { return; }
        let dt = (b - a).max(0.016) as f32;
        let (mut vx, mut vy) = ((u - x) / dt, (v - y) / dt);
        // Don't turn a small sideways drift into a long horizontal scroll.
        if vx.abs() < vy.abs() * 0.18 { vx = 0.0; }
        if vy.abs() < vx.abs() * 0.18 { vy = 0.0; }
        let speed = vx.hypot(vy);
        if !speed.is_finite() || speed < 170.0 { return; }
        let scale = (4400.0 / speed).min(1.0);
        self.velocity = (vx * scale, vy * scale);
        self.time = now;
    }

    pub fn step(&mut self, now: f64) -> (f32, f32) {
        let dt = (now - self.time) as f32;
        self.time = now;
        if !(0.0..=0.12).contains(&dt) {
            self.velocity = (0.0, 0.0);
            return (0.0, 0.0);
        }
        const TAU: f32 = 0.265;
        let decay = (-dt / TAU).exp();
        let (x, y) = self.velocity;
        let distance = TAU * (1.0 - decay);
        self.velocity = if x.hypot(y) * decay < 22.0 { (0.0, 0.0) } else { (x * decay, y * decay) };
        (x * distance, y * distance)
    }
}

#[cfg(test)]
mod tests {
    use super::Motion;
    fn swipe() -> Motion {
        let mut m = Motion::default();
        m.begin(0.0, 0.0, 0.0);
        m.record(0.05, 1.0, -40.0);
        m.record(0.05, 2.0, -70.0);
        m
    }

    #[test]
    fn opposite_flicks_coast_equally_after_leaving_a_short_list() {
        let distance = |sign: f32| {
            let mut m = Motion::default();
            m.begin(0.0, 20.0, 100.0);
            m.record(0.04, 20.0, 100.0 + sign * 120.0);
            m.lift(0.05);
            m.step(0.07).1
        };
        assert!(distance(1.0) > 0.0);
        assert_eq!(distance(-1.0), -distance(1.0));
    }

    #[test]
    fn paused_slow_and_interrupted_swipes_stop() {
        let mut m = swipe();
        m.lift(0.2);
        assert!(!m.moving());
        m.begin(1.0, 0.0, 0.0);
        m.record(1.05, 0.0, 2.0);
        m.lift(1.06);
        assert!(!m.moving());
        let mut m = swipe();
        m.lift(0.06);
        assert!(m.moving());
        m.begin(0.07, 4.0, 9.0);
        assert!(!m.moving());
        let mut m = swipe();
        m.lift(0.06);
        assert_eq!(m.step(2.0), (0.0, 0.0));
    }

    #[test]
    fn glide_decelerates_and_distance_is_refresh_rate_independent() {
        let distance = |hz: usize| {
            let mut m = swipe();
            m.lift(0.05);
            let mut total = 0.0;
            let mut previous = f32::INFINITY;
            for i in 1..=hz*3 {
                let (x,y) = m.step(0.05 + i as f64 / hz as f64);
                assert_eq!(x, 0.0);
                assert!(y <= 0.0 && -y <= previous);
                previous = -y;
                total -= y;
            }
            assert!(!m.moving() && total > 70.0);
            total
        };
        assert!((distance(60) - distance(120)).abs() < 1.0);
    }
}
