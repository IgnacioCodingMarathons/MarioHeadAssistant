#include <stddef.h>
#include <math.h>
#include <stdlib.h>

#if defined(_WIN32)
#define MARIO_API __declspec(dllexport)
#else
#define MARIO_API __attribute__((visibility("default")))
#endif

MARIO_API int mario_bytes_equal(const unsigned char *left, const unsigned char *right, size_t length) {
    if (left == NULL || right == NULL) {
        return 0;
    }
    for (size_t index = 0; index < length; ++index) {
        if (left[index] != right[index]) {
            return 0;
        }
    }
    return 1;
}

MARIO_API int mario_detect_red(const unsigned char *rgb, size_t width, size_t height,
                               float *center_x, float *center_y, float *angle,
                               float *span) {
    if (rgb == NULL || width == 0 || height == 0 || center_x == NULL ||
        center_y == NULL || angle == NULL || span == NULL) {
        return 0;
    }
    double sum_x = 0.0, sum_y = 0.0, sum_xx = 0.0, sum_yy = 0.0, sum_xy = 0.0;
    size_t count = 0, min_x = width, max_x = 0;
    for (size_t y = 8; y + 8 < height; ++y) {
        for (size_t x = 18; x + 18 < width; ++x) {
            const unsigned char *pixel = rgb + ((y * width + x) * 3);
            const float red = pixel[0], green = pixel[1], blue = pixel[2];
            if (red <= 35.0f || red <= green * 1.18f || red <= blue * 1.12f) {
                continue;
            }
            sum_x += (double)x;
            sum_y += (double)y;
            sum_xx += (double)x * (double)x;
            sum_yy += (double)y * (double)y;
            sum_xy += (double)x * (double)y;
            if (x < min_x) min_x = x;
            if (x > max_x) max_x = x;
            ++count;
        }
    }
    if (count < 80) return 0;
    const double mean_x = sum_x / (double)count;
    const double mean_y = sum_y / (double)count;
    const double covariance_xx = sum_xx / (double)count - mean_x * mean_x;
    const double covariance_yy = sum_yy / (double)count - mean_y * mean_y;
    const double covariance_xy = sum_xy / (double)count - mean_x * mean_y;
    *center_x = (float)(mean_x / (double)width - 0.5);
    *center_y = (float)(mean_y / (double)height - 0.5);
    *angle = (float)(0.5 * atan2(2.0 * covariance_xy, covariance_xx - covariance_yy) * 57.29577951308232);
    *span = (float)(max_x - min_x);
    return 1;
}

MARIO_API int mario_detect_pose(const unsigned char *rgb, size_t width, size_t height,
                                float *center_x, float *center_y, float *angle,
                                float *span) {
    if (rgb == NULL || width == 0 || height == 0 || center_x == NULL ||
        center_y == NULL || angle == NULL || span == NULL) return 0;
    double sx = 0.0, sy = 0.0, sxx = 0.0, syy = 0.0, sxy = 0.0;
    size_t count = 0, min_x = width, max_x = 0;
    for (size_t y = 8; y + 8 < height; ++y) {
        for (size_t x = 18; x + 18 < width; ++x) {
            const unsigned char *pixel = rgb + ((y * width + x) * 3);
            const unsigned char maxv = pixel[0] > pixel[1] ? (pixel[0] > pixel[2] ? pixel[0] : pixel[2]) : (pixel[1] > pixel[2] ? pixel[1] : pixel[2]);
            const unsigned char minv = pixel[0] < pixel[1] ? (pixel[0] < pixel[2] ? pixel[0] : pixel[2]) : (pixel[1] < pixel[2] ? pixel[1] : pixel[2]);
            if (maxv < 35 || (unsigned int)maxv - (unsigned int)minv < 28) continue;
            sx += x; sy += y; sxx += (double)x * x; syy += (double)y * y; sxy += (double)x * y;
            if (x < min_x) min_x = x;
            if (x > max_x) max_x = x;
            ++count;
        }
    }
    if (count < 180) return 0;
    const double mx = sx / count, my = sy / count;
    const double cxx = sxx / count - mx * mx, cyy = syy / count - my * my, cxy = sxy / count - mx * my;
    *center_x = (float)(mx / width - 0.5);
    *center_y = (float)(my / height - 0.5);
    *angle = (float)(0.5 * atan2(2.0 * cxy, cxx - cyy) * 57.29577951308232);
    *span = (float)(max_x - min_x);
    return 1;
}

MARIO_API size_t mario_pcm_envelope(const short *samples, size_t count,
                                    float *output, size_t bins) {
    if (samples == NULL || output == NULL || count == 0 || bins == 0) return 0;
    for (size_t bin = 0; bin < bins; ++bin) {
        size_t begin = (bin * count) / bins;
        size_t end = ((bin + 1) * count) / bins;
        if (end <= begin) end = begin + 1;
        if (end > count) end = count;
        double total = 0.0;
        for (size_t index = begin; index < end; ++index) {
            short value = samples[index];
            total += value < 0 ? -(double)value : (double)value;
        }
        output[bin] = (float)(total / (double)(end - begin) / 32768.0);
    }
    return bins;
}

MARIO_API size_t mario_vocoder_apply(const short *voice, const float *carrier,
                                     short *output, size_t frames, size_t channels) {
    if (voice == NULL || carrier == NULL || output == NULL || frames == 0 || channels == 0) return 0;
    const double centers[8] = {220.0, 360.0, 560.0, 850.0, 1250.0, 1800.0, 2600.0, 3800.0};
    const double bandwidth[8] = {120.0, 160.0, 220.0, 280.0, 360.0, 500.0, 700.0, 900.0};
    double mod_x1[8] = {0}, mod_x2[8] = {0}, mod_y1[8] = {0}, mod_y2[8] = {0};
    double car_x1[8] = {0}, car_x2[8] = {0}, car_y1[8] = {0}, car_y2[8] = {0};
    double envelope[8] = {0};
    double peak = 0.0;
    double *rendered = (double *)malloc(frames * sizeof(double));
    if (rendered == NULL) return 0;
    for (size_t frame = 0; frame < frames; ++frame) {
        double modulator = 0.0;
        for (size_t channel = 0; channel < channels; ++channel) {
            short sample = voice[frame * channels + channel];
            modulator += (double)sample / 32768.0;
        }
        modulator /= (double)channels;
        double mixed = 0.0;
        for (size_t band = 0; band < 8; ++band) {
            double omega = 2.0 * 3.141592653589793 * centers[band] / 44100.0;
            double alpha = sin(omega) * sinh(log(2.0) / 2.0 * bandwidth[band] / centers[band] * omega / sin(omega));
            double b0 = alpha;
            double b1 = 0.0;
            double b2 = -alpha;
            double a0 = 1.0 + alpha;
            double a1 = -2.0 * cos(omega);
            double a2 = 1.0 - alpha;
            double mod = (b0 / a0) * modulator + (b1 / a0) * mod_x1[band] + (b2 / a0) * mod_x2[band]
                       - (a1 / a0) * mod_y1[band] - (a2 / a0) * mod_y2[band];
            mod_x2[band] = mod_x1[band]; mod_x1[band] = modulator;
            mod_y2[band] = mod_y1[band]; mod_y1[band] = mod;
            double car = (b0 / a0) * carrier[frame] + (b1 / a0) * car_x1[band] + (b2 / a0) * car_x2[band]
                       - (a1 / a0) * car_y1[band] - (a2 / a0) * car_y2[band];
            car_x2[band] = car_x1[band]; car_x1[band] = carrier[frame];
            car_y2[band] = car_y1[band]; car_y1[band] = car;
            double rectified = fabs(mod);
            envelope[band] += (rectified - envelope[band]) * (rectified > envelope[band] ? 0.08 : 0.015);
            mixed += car * envelope[band] * 4.5;
        }
        rendered[frame] = mixed / 8.0;
        if (fabs(rendered[frame]) > peak) peak = fabs(rendered[frame]);
    }
    double gain = peak > 0.82 ? 0.82 / peak : 0.92;
    for (size_t frame = 0; frame < frames; ++frame) {
        double value = rendered[frame] * gain;
        if (value > 0.82) value = 0.82;
        if (value < -0.82) value = -0.82;
        short sample = (short)(value * 32767.0);
        for (size_t channel = 0; channel < channels; ++channel) output[frame * channels + channel] = sample;
    }
    free(rendered);
    return frames;
}
