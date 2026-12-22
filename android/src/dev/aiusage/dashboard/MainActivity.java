package dev.aiusage.dashboard;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/**
 * AI 사용량 대시보드 — 가로 전용, 고른 서비스를 한 화면에 나란히 보여 준다.
 * 데이터는 컴퓨터가 USB(adb)로 넣어 주는 usage.json. 네트워크·권한을 쓰지 않는다.
 */
public class MainActivity extends Activity {
    static final int BG = Color.parseColor("#0B1220");
    static final int CARD = Color.parseColor("#151E2E");
    static final int TRACK = Color.parseColor("#263247");
    static final int TEXT = Color.parseColor("#E5E7EB");
    static final int MUTED = Color.parseColor("#94A3B8");
    static final int DIM = Color.parseColor("#64748B");
    static final int GREEN = Color.parseColor("#34D399");
    static final int AMBER = Color.parseColor("#F59E0B");
    static final int RED = Color.parseColor("#F87171");

    private final Handler handler = new Handler(Looper.getMainLooper());
    private LinearLayout root;
    private SharedPreferences prefs;
    private boolean settings = false;      // 설정 화면을 보고 있는지
    private long refreshAt = 0;            // 새로 고침을 누른 시각 (0 = 대기 중 아님)
    private long refreshBase = 0;          // 누를 때의 집계 시각. 이보다 새 파일이 오면 완료
    private boolean refreshFailed = false;
    static final long REFRESH_TIMEOUT = 90_000;
    private final Runnable tick = new Runnable() {
        @Override public void run() { immersive(); render(); handler.postDelayed(this, refreshAt > 0 ? 1_000 : 30_000); }
    };

    /** 어떤 화면이든 짧은 변을 411dp로 맞춰, 작은 폰에서도 태블릿에서도 같은 배치가 한 화면에 들어오게 한다. */
    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(base);
        DisplayMetrics m = new DisplayMetrics();
        ((WindowManager) base.getSystemService(WINDOW_SERVICE)).getDefaultDisplay().getRealMetrics(m);
        Configuration c = new Configuration();
        c.densityDpi = Math.round(Math.min(m.widthPixels, m.heightPixels) * 160f / 411f);
        c.fontScale = 1f;
        applyOverrideConfiguration(c);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences("dash", MODE_PRIVATE);
        getWindow().setNavigationBarColor(BG);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);  // 상태바를 확실히 숨긴다
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        int p = dp(10);
        root.setPadding(p, dp(6), p, p);
        setContentView(root);
        applyKeepOn();
    }

    @Override protected void onResume() { super.onResume(); immersive(); handler.post(tick); }
    @Override protected void onPause() { super.onPause(); handler.removeCallbacks(tick); }
    @Override public void onWindowFocusChanged(boolean f) { super.onWindowFocusChanged(f); if (f) immersive(); }

    @Override public void onBackPressed() {
        if (settings) { settings = false; render(); } else super.onBackPressed();
    }

    /** 네트워크 권한 없이 로그 한 줄로 컴퓨터에 갱신을 요청한다 (컴퓨터의 refresh_watch.py가 USB로 읽는다). */
    private void requestRefresh(long generated) {
        if (refreshAt > 0) return;
        refreshAt = System.currentTimeMillis();
        refreshBase = generated;
        refreshFailed = false;
        Log.i("AiUsageRefresh", "request " + refreshAt);
        handler.removeCallbacks(tick);
        handler.post(tick);
    }

    private TextView button(String s, int color, View.OnClickListener l) {
        TextView t = text(s, 13, color, true);
        t.setSingleLine(true);
        t.setPadding(dp(10), dp(5), dp(10), dp(5));
        t.setBackground(round(TRACK, 12));
        t.setOnClickListener(l);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
        lp.setMargins(dp(6), 0, 0, 0);
        t.setLayoutParams(lp);
        return t;
    }

    private void immersive() {
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    private void applyKeepOn() {
        if (prefs.getBoolean("keep_on", false)) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private void render() {
        root.removeAllViews();
        long now = System.currentTimeMillis();
        File f = new File(getExternalFilesDir(null), "usage.json");
        JSONObject data = null;
        try { data = new JSONObject(read(f)); } catch (Exception ignored) { }

        final long gen = data == null ? 0 : parseIso(data.optString("generated_at"));
        if (refreshAt > 0) {
            if (gen > refreshBase) refreshAt = 0;
            else if (now - refreshAt > REFRESH_TIMEOUT) { refreshAt = 0; refreshFailed = true; }
        }

        // 상단 바: 제목 · 시계 · 집계 시각 · 새로 고침 · 설정
        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.addView(text(settings ? "설정" : "AI 사용량", 20, TEXT, true));
        TextView clock = text(settings ? "  AI 앱 연결" : "  " + fmt(now, "M월 d일 (E) a h:mm"), 15, MUTED, false);
        clock.setSingleLine(true);
        bar.addView(clock, new LinearLayout.LayoutParams(0, -2, 1));
        if (refreshFailed) bar.addView(text("컴퓨터 응답 없음 · USB 연결 확인", 13, AMBER, false));
        else if (data != null) bar.addView(text("집계 " + ago(now, gen), 13, DIM, false));
        bar.addView(button(refreshAt > 0 ? "↻ 갱신 중…" : "↻ 새로 고침", refreshAt > 0 ? AMBER : TEXT, v -> requestRefresh(gen)));
        if (settings) {
            boolean on = prefs.getBoolean("keep_on", false);
            bar.addView(button(on ? "● 화면 켜둠" : "○ 화면 자동꺼짐", on ? GREEN : MUTED, v -> {
                prefs.edit().putBoolean("keep_on", !prefs.getBoolean("keep_on", false)).apply();
                applyKeepOn();
                render();
            }));
        }
        bar.addView(button(settings ? "닫기" : "설정", TEXT, v -> { settings = !settings; render(); }));
        root.addView(bar, new LinearLayout.LayoutParams(-1, dp(36)));

        if (data == null) {
            TextView t = text(f.exists() ? "usage.json을 읽지 못했습니다." : "아직 데이터가 없습니다. 컴퓨터에서 설치 파일을 실행해 주세요.", 16, AMBER, true);
            t.setGravity(Gravity.CENTER);
            root.addView(t, new LinearLayout.LayoutParams(-1, 0, 1));
            return;
        }

        JSONArray ps = data.optJSONArray("providers");
        if (settings) { root.addView(settingsList(ps, now), new LinearLayout.LayoutParams(-1, 0, 1)); return; }

        List<JSONObject> shown = new ArrayList<>();
        for (int i = 0; ps != null && i < ps.length(); i++)
            if (visible(ps.optJSONObject(i))) shown.add(ps.optJSONObject(i));
        if (shown.isEmpty()) {
            TextView t = text("표시할 서비스가 없습니다. 설정에서 켜 주세요.", 16, MUTED, true);
            t.setGravity(Gravity.CENTER);
            root.addView(t, new LinearLayout.LayoutParams(-1, 0, 1));
            return;
        }
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < shown.size(); i++) {
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -1, 1);
            lp.setMargins(i == 0 ? 0 : dp(4), dp(4), i == shown.size() - 1 ? 0 : dp(4), 0);
            row.addView(column(shown.get(i), now), lp);
        }
        root.addView(row, new LinearLayout.LayoutParams(-1, 0, 1));
    }

    // ---------- 설정: AI 앱 연결 ----------
    private boolean visible(JSONObject p) { return prefs.getBoolean("show_" + p.optString("id"), true); }

    private View settingsList(JSONArray ps, long now) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        for (int i = 0; ps != null && i < ps.length(); i++) {
            JSONObject p = ps.optJSONObject(i);
            JSONObject cn = p.optJSONObject("connection");
            if (cn == null) cn = new JSONObject();
            JSONArray la = p.optJSONArray("limits");
            long at = parseIso(p.optString("limits_at"));
            String st; int sc;
            if (la == null || la.length() == 0) { st = "연결 안 됨"; sc = RED; }
            else if (cn.optBoolean("error")) { st = "확인 필요"; sc = AMBER; }
            else if (now - at > 24 * 3600_000L) { st = "오래된 값"; sc = AMBER; }
            else { st = "연결됨"; sc = GREEN; }

            LinearLayout r = new LinearLayout(this);
            r.setGravity(Gravity.CENTER_VERTICAL);
            r.setBackground(round(CARD, 12));
            r.setPadding(dp(12), 0, dp(10), 0);
            r.addView(text(p.optString("name"), 18, parseColor(p.optString("color"), TEXT), true),
                    new LinearLayout.LayoutParams(dp(84), -2));
            LinearLayout mid = new LinearLayout(this);
            mid.setOrientation(LinearLayout.VERTICAL);
            TextView a = text(cn.optString("how") + (at > 0 ? " · 한도 " + agoShort(now, at) : ""), 13, TEXT, false);
            TextView b = text(cn.optString("guide"), 12, MUTED, false);
            a.setSingleLine(true);
            b.setSingleLine(true);
            b.setEllipsize(TextUtils.TruncateAt.END);
            mid.addView(a);
            mid.addView(b);
            r.addView(mid, new LinearLayout.LayoutParams(0, -2, 1));
            r.addView(text("● " + st, 13, sc, true));
            final boolean on = visible(p);
            final String key = "show_" + p.optString("id");
            TextView tg = button(on ? "표시 켜짐" : "표시 꺼짐", on ? GREEN : DIM, v -> {
                prefs.edit().putBoolean(key, !on).apply();
                render();
            });
            ((LinearLayout.LayoutParams) tg.getLayoutParams()).setMargins(dp(14), 0, 0, 0);
            r.addView(tg);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, 0, 1);
            lp.setMargins(0, dp(6), 0, 0);
            box.addView(r, lp);
        }
        return box;
    }

    // ---------- 서비스 한 칸 ----------
    private View column(JSONObject p, long now) {
        int pc = parseColor(p.optString("color"), TEXT);
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setBackground(round(CARD, 14));
        int pad = dp(9);
        c.setPadding(pad, dp(7), pad, dp(7));

        // 이름 · 플랜 + 색 띠
        LinearLayout head = new LinearLayout(this);
        head.setGravity(Gravity.CENTER_VERTICAL);
        TextView nm = text(p.optString("name"), 19, pc, true);
        nm.setSingleLine(true);
        head.addView(nm, new LinearLayout.LayoutParams(-2, -2));
        head.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1));
        String plan = p.optString("plan");
        if (!plan.isEmpty()) {
            TextView pl = text(plan, 11, pc, true);
            pl.setSingleLine(true);
            pl.setEllipsize(TextUtils.TruncateAt.END);
            pl.setMaxWidth(dp(70));
            pl.setPadding(dp(5), dp(1), dp(5), dp(1));
            pl.setBackground(round(Color.argb(40, Color.red(pc), Color.green(pc), Color.blue(pc)), 8));
            head.addView(pl);
        }
        c.addView(head);
        View stripe = new View(this);
        stripe.setBackground(round(pc, 2));
        LinearLayout.LayoutParams sl = new LinearLayout.LayoutParams(-1, dp(3));
        sl.setMargins(0, dp(4), 0, dp(4));
        c.addView(stripe, sl);

        // 한도: collect.py가 정한 우선순위 순
        List<JSONObject> lims = new ArrayList<>();
        JSONArray la = p.optJSONArray("limits");
        for (int i = 0; la != null && i < la.length(); i++) lims.add(la.optJSONObject(i));
        // 순서는 collect.py가 정한 우선순위를 그대로 따른다 (첫 번째 = 큰 게이지)

        Ring ring = new Ring(this);
        if (!lims.isEmpty()) {
            JSONObject top = lims.get(0);
            long reset = parseIso(top.optString("resets_at"));
            boolean passed = reset > 0 && reset <= now;
            double v = top.optDouble("percent", 0);
            ring.set(passed ? 0 : v, passed ? DIM : colorFor(v), passed ? "초기화됨" : pct(v), top.optString("label"),
                    passed ? "새 값 대기" : reset > 0 ? "↻ " + dur(reset - now)
                            : top.optString("resets_text").isEmpty() ? "" : "↻ " + top.optString("resets_text"));
        } else {
            ring.set(-1, DIM, "—", "한도 정보 없음", "");
        }
        c.addView(ring, new LinearLayout.LayoutParams(-1, dp(116)));

        // 나머지 한도 막대
        for (int i = 1; i < lims.size() && i < 3; i++) c.addView(limitBar(lims.get(i), now, parseIso(p.optString("limits_at"))));
        if (!lims.isEmpty()) {
            long at = parseIso(p.optString("limits_at"));
            TextView s = text("한도 기준 " + agoShort(now, at), 11, DIM, false);
            s.setGravity(Gravity.CENTER);
            c.addView(s, new LinearLayout.LayoutParams(-1, -2));
        } else {
            JSONArray notes = p.optJSONArray("notes");
            if (notes != null && notes.length() > 0) {
                TextView s = text(notes.optString(0), 11.5f, MUTED, false);
                s.setGravity(Gravity.CENTER);
                c.addView(s, new LinearLayout.LayoutParams(-1, -2));
            }
        }

        View spacer = new View(this);
        c.addView(spacer, new LinearLayout.LayoutParams(-1, 0, 1));

        // 7일 사용량
        boolean req = "requests".equals(p.optString("unit"));
        JSONObject usage = p.optJSONObject("usage");
        JSONObject w7 = usage == null ? null : usage.optJSONObject("window_7d");
        JSONObject w5 = usage == null ? null : usage.optJSONObject("window_5h");
        long t7 = sum(w7, req), t5 = sum(w5, req);
        LinearLayout tot = new LinearLayout(this);
        tot.setGravity(Gravity.BOTTOM);
        tot.addView(text("7일 ", 12, MUTED, false));
        TextView big = text(t7 > 0 ? amount(t7, req) : "기록 없음", 18, t7 > 0 ? TEXT : DIM, true);
        big.setSingleLine(true);
        tot.addView(big, new LinearLayout.LayoutParams(0, -2, 1));
        if (t7 > 0) {
            TextView five = text("5h " + amount(t5, req), 11.5f, MUTED, false);
            five.setSingleLine(true);
            tot.addView(five);
        }
        c.addView(tot);

        Bars bars = new Bars(this);
        bars.set(usage == null ? null : usage.optJSONArray("daily"), req, pc);
        LinearLayout.LayoutParams bl = new LinearLayout.LayoutParams(-1, dp(44));
        bl.setMargins(0, dp(3), 0, dp(4));
        c.addView(bars, bl);

        // 모델 비중
        Share share = new Share(this);
        List<String> legend = share.set(w7, req, pc);
        LinearLayout.LayoutParams shl = new LinearLayout.LayoutParams(-1, dp(8));
        shl.setMargins(0, 0, 0, dp(3));
        c.addView(share, shl);
        for (int i = 0; i < 2; i++) {  // 칸마다 높이를 맞추려고 범례 두 줄 자리를 항상 둔다
            String s = i < legend.size() ? legend.get(i) : " ";
            TextView t = text(s, 11.5f, i == 0 ? pc : MUTED, false);
            t.setSingleLine(true);
            t.setEllipsize(TextUtils.TruncateAt.END);
            c.addView(t);
        }
        return c;
    }

    private View limitBar(JSONObject l, long now, long mainAt) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(0, dp(2), 0, dp(3));
        long reset = parseIso(l.optString("resets_at"));
        boolean passed = reset > 0 && reset <= now;
        double v = passed ? 0 : l.optDouble("percent", 0);
        int col = passed ? DIM : colorFor(v);
        LinearLayout r = new LinearLayout(this);
        TextView lab = text(l.optString("label"), 12, TEXT, false);
        lab.setSingleLine(true);
        lab.setEllipsize(TextUtils.TruncateAt.END);
        r.addView(lab, new LinearLayout.LayoutParams(0, -2, 1));
        r.addView(text(passed ? "초기화됨" : pct(v), 13.5f, col, true));
        box.addView(r);
        LinearLayout mr = new LinearLayout(this);  // 막대 옆에 초기화 남은 시간을 붙여 한 줄을 아낀다
        mr.setGravity(Gravity.CENTER_VERTICAL);
        Meter m = new Meter(this);
        m.set(v, col);
        LinearLayout.LayoutParams ml = new LinearLayout.LayoutParams(0, dp(6), 1);
        ml.setMargins(0, dp(3), 0, dp(3));
        mr.addView(m, ml);
        String rt = reset > 0 ? (passed ? "" : dur(reset - now)) : l.optString("resets_text");
        long asOf = parseIso(l.optString("as_of"));
        boolean older = !passed && asOf > 0 && mainAt - asOf > 3600_000L;  // 큰 게이지보다 오래된 값이면 나이를 밝힌다
        if (older || !rt.isEmpty()) {
            TextView t = text(older ? " " + agoShort(now, asOf) + " 값" : " ↻" + rt, 10.5f, DIM, false);
            t.setSingleLine(true);
            mr.addView(t);
        }
        box.addView(mr);
        return box;
    }

    // ---------- 그림 뷰 ----------
    static class Ring extends View {
        double v; int color; String big = "", label = "", sub = "";
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Ring(Context c) { super(c); }
        void set(double v, int color, String big, String label, String sub) {
            this.v = v; this.color = color; this.big = big; this.label = label; this.sub = sub; invalidate();
        }
        @Override protected void onDraw(Canvas cv) {
            float d = getResources().getDisplayMetrics().density;
            float h = getHeight(), w = getWidth();
            float r = Math.min(w, h) / 2f - 7 * d;
            float cx = w / 2f, cy = h / 2f;
            RectF o = new RectF(cx - r, cy - r, cx + r, cy + r);
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeCap(Paint.Cap.ROUND);
            p.setStrokeWidth(9 * d);
            p.setColor(TRACK);
            cv.drawArc(o, 135, 270, false, p);
            if (v > 0) {
                p.setColor(color);
                cv.drawArc(o, 135, (float) (270 * Math.min(100, v) / 100.0), false, p);
            }
            p.setStyle(Paint.Style.FILL);
            p.setTextAlign(Paint.Align.CENTER);
            p.setColor(v < 0 ? DIM : color);
            p.setTypeface(Typeface.DEFAULT_BOLD);
            p.setTextSize((big.length() > 4 ? 17 : 28) * d);
            cv.drawText(big, cx, cy + 7 * d, p);
            p.setTypeface(Typeface.DEFAULT);
            p.setColor(TEXT);
            p.setTextSize(11.5f * d);
            cv.drawText(fit(label, r * 1.75f), cx, cy + 22 * d, p);
            p.setColor(MUTED);
            p.setTextSize(11.5f * d);
            cv.drawText(sub, cx, cy + r + 4 * d, p);
        }
        private String fit(String s, float maxW) {
            if (p.measureText(s) <= maxW) return s;
            while (s.length() > 1 && p.measureText(s + "…") > maxW) s = s.substring(0, s.length() - 1);
            return s + "…";
        }
    }

    static class Meter extends View {
        double v; int color;
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Meter(Context c) { super(c); }
        void set(double v, int color) { this.v = v; this.color = color; invalidate(); }
        @Override protected void onDraw(Canvas cv) {
            float h = getHeight(), w = getWidth(), rr = h / 2f;
            p.setColor(TRACK);
            cv.drawRoundRect(new RectF(0, 0, w, h), rr, rr, p);
            if (v > 0) {
                p.setColor(color);
                cv.drawRoundRect(new RectF(0, 0, Math.max(h, (float) (w * Math.min(100, v) / 100.0)), h), rr, rr, p);
            }
        }
    }

    /** 최근 7일 일별 막대 — 오늘은 진하게. */
    static class Bars extends View {
        long[] vals = new long[0]; String[] days = new String[0]; int color;
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Bars(Context c) { super(c); }
        void set(JSONArray daily, boolean req, int color) {
            this.color = color;
            int n = daily == null ? 0 : daily.length();
            vals = new long[n]; days = new String[n];
            for (int i = 0; i < n; i++) {
                JSONObject d = daily.optJSONObject(i);
                vals[i] = req ? d.optLong("messages") : d.optLong("total");
                String s = d.optString("date");
                days[i] = s.length() >= 5 ? s.substring(3) : s;
            }
            invalidate();
        }
        @Override protected void onDraw(Canvas cv) {
            int n = vals.length;
            if (n == 0) return;
            float d = getResources().getDisplayMetrics().density;
            float w = getWidth(), h = getHeight(), lab = 13 * d, top = 2 * d;
            long max = 1;
            for (long v : vals) max = Math.max(max, v);
            float slot = w / n, bw = slot * 0.62f;
            p.setTextAlign(Paint.Align.CENTER);
            p.setTextSize(10 * d);
            for (int i = 0; i < n; i++) {
                float x = slot * i + (slot - bw) / 2f;
                float bh = (h - lab - top) * vals[i] / (float) max;
                p.setColor(TRACK);
                cv.drawRoundRect(new RectF(x, top, x + bw, h - lab), 2 * d, 2 * d, p);
                if (vals[i] > 0) {
                    p.setColor(i == n - 1 ? color : Color.argb(150, Color.red(color), Color.green(color), Color.blue(color)));
                    cv.drawRoundRect(new RectF(x, h - lab - Math.max(2 * d, bh), x + bw, h - lab), 2 * d, 2 * d, p);
                }
                p.setColor(i == n - 1 ? TEXT : DIM);
                cv.drawText(days[i], x + bw / 2f, h - 1 * d, p);
            }
        }
    }

    /** 7일 모델 비중 가로 누적 막대 + 상위 2개 범례. */
    static class Share extends View {
        final List<Long> vals = new ArrayList<>(); final List<Integer> cols = new ArrayList<>();
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Share(Context c) { super(c); }
        List<String> set(JSONObject w, boolean req, int color) {
            vals.clear(); cols.clear();
            List<String> legend = new ArrayList<>();
            if (w == null || w.length() == 0) return legend;
            List<String> names = new ArrayList<>();
            for (Iterator<String> it = w.keys(); it.hasNext(); ) names.add(it.next());
            final JSONObject fw = w;
            names.sort((a, b) -> Long.compare(metric(fw.optJSONObject(b), req), metric(fw.optJSONObject(a), req)));
            long total = 0;
            for (String n : names) total += metric(w.optJSONObject(n), req);
            int[] alpha = {255, 170, 110, 70, 45};
            for (int i = 0; i < names.size(); i++) {
                long v = metric(w.optJSONObject(names.get(i)), req);
                vals.add(v);
                int a = alpha[Math.min(i, alpha.length - 1)];
                cols.add(Color.argb(a, Color.red(color), Color.green(color), Color.blue(color)));
                if (i < 2 && total > 0) legend.add((i == 0 ? "● " : "○ ") + shortModel(names.get(i)) + " " + Math.round(100.0 * v / total) + "%");
            }
            invalidate();
            return legend;
        }
        @Override protected void onDraw(Canvas cv) {
            float w = getWidth(), h = getHeight(), rr = h / 2f;
            long total = 0;
            for (long v : vals) total += v;
            p.setColor(TRACK);
            cv.drawRoundRect(new RectF(0, 0, w, h), rr, rr, p);
            if (total == 0) return;
            float x = 0;
            cv.save();
            android.graphics.Path clip = new android.graphics.Path();
            clip.addRoundRect(new RectF(0, 0, w, h), rr, rr, android.graphics.Path.Direction.CW);
            cv.clipPath(clip);
            for (int i = 0; i < vals.size(); i++) {
                float seg = w * vals.get(i) / total;
                p.setColor(cols.get(i));
                cv.drawRect(x, 0, x + seg, h, p);
                x += seg;
            }
            cv.restore();
        }
    }

    // ---------- helpers ----------
    static String shortModel(String m) {
        for (String pre : new String[]{"claude-", "gemini-"}) if (m.startsWith(pre)) m = m.substring(pre.length());
        return m;
    }

    static long metric(JSONObject m, boolean req) {
        if (m == null) return 0;
        if (req) return m.optLong("messages");
        return m.optLong("input") + m.optLong("output") + m.optLong("cache_read") + m.optLong("cache_write");
    }

    static long sum(JSONObject w, boolean req) {
        long s = 0;
        if (w == null) return 0;
        for (Iterator<String> it = w.keys(); it.hasNext(); ) s += metric(w.optJSONObject(it.next()), req);
        return s;
    }

    static double eff(JSONObject l, long now) {
        long r = parseIso(l.optString("resets_at"));
        if (r > 0 && r <= now) return -1;
        return l.optDouble("percent", 0);
    }

    static String amount(long v, boolean req) { return req ? v + "건" : human(v); }
    static int colorFor(double v) { return v >= 90 ? RED : v >= 70 ? AMBER : GREEN; }

    static String pct(double v) {
        return (Math.abs(v - Math.round(v)) < 0.05 ? String.valueOf(Math.round(v)) : String.format(Locale.US, "%.1f", v)) + "%";
    }

    static int parseColor(String s, int def) { try { return Color.parseColor(s); } catch (Exception e) { return def; } }

    private GradientDrawable round(int color, int radiusDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(radiusDp));
        return g;
    }

    private TextView text(String s, float sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setIncludeFontPadding(false);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private static String read(File f) throws Exception {
        try (FileInputStream in = new FileInputStream(f)) {
            byte[] b = new byte[(int) f.length()];
            int off = 0;
            while (off < b.length) {
                int r = in.read(b, off, b.length - off);
                if (r < 0) break;
                off += r;
            }
            return new String(b, 0, off, StandardCharsets.UTF_8);
        }
    }

    static long parseIso(String s) {
        if (s == null || s.isEmpty() || "null".equals(s)) return 0;
        String[] fmts = {"yyyy-MM-dd'T'HH:mm:ss.SSSXXX", "yyyy-MM-dd'T'HH:mm:ssXXX", "yyyy-MM-dd'T'HH:mm:ss.SSSX", "yyyy-MM-dd'T'HH:mm:ssX"};
        for (String fmt : fmts) {
            try {
                SimpleDateFormat f = new SimpleDateFormat(fmt, Locale.US);
                f.setTimeZone(TimeZone.getTimeZone("UTC"));
                Date d = f.parse(s);
                if (d != null) return d.getTime();
            } catch (Exception ignored) { }
        }
        return 0;
    }

    static String fmt(long t, String pattern) {
        SimpleDateFormat f = new SimpleDateFormat(pattern, Locale.KOREA);
        return f.format(new Date(t));
    }

    static String dur(long ms) {
        long m = ms / 60000;
        long d = m / 1440, h = (m % 1440) / 60, mm = m % 60;
        if (d > 0) return d + "일 " + h + "시간";
        if (h > 0) return h + "시간 " + mm + "분";
        return mm + "분";
    }

    static String agoShort(long now, long t) {
        if (t <= 0) return "시각 미상";
        long m = Math.max(0, (now - t) / 60000);
        return m < 1 ? "방금" : m < 60 ? m + "분 전" : m < 1440 ? (m / 60) + "시간 전" : (m / 1440) + "일 전";
    }

    static String ago(long now, long t) {
        if (t <= 0) return "시각 미상";
        return agoShort(now, t) + " (" + fmt(t, "a h:mm") + ")";
    }

    static String human(long n) {
        if (n >= 1_000_000_000L) return String.format(Locale.US, "%.2fB", n / 1e9);
        if (n >= 100_000_000L) return String.format(Locale.US, "%.0fM", n / 1e6);
        if (n >= 1_000_000L) return String.format(Locale.US, "%.1fM", n / 1e6);
        if (n >= 100_000L) return String.format(Locale.US, "%.0fK", n / 1e3);
        if (n >= 1_000L) return String.format(Locale.US, "%.1fK", n / 1e3);
        return String.valueOf(n);
    }
}
