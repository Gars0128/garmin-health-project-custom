using Toybox.Lang;

//! Создан tools/organs.py, руками не править. Кадры органа: 5 для полёта (от прозрачного к полному), дальше движение.
module Organs {
    function ids(name as Lang.String, tone as Lang.String) as Lang.Array {
        if (name.equals("Нервы") && tone.equals("good")) {
            return [Rez.Drawables.brain_good_fly0, Rez.Drawables.brain_good_fly1, Rez.Drawables.brain_good_fly2, Rez.Drawables.brain_good_fly3, Rez.Drawables.brain_good_fly4, Rez.Drawables.brain_good_0, Rez.Drawables.brain_good_1, Rez.Drawables.brain_good_2, Rez.Drawables.brain_good_3, Rez.Drawables.brain_good_4, Rez.Drawables.brain_good_5, Rez.Drawables.brain_good_6, Rez.Drawables.brain_good_7, Rez.Drawables.brain_good_8, Rez.Drawables.brain_good_9, Rez.Drawables.brain_good_10, Rez.Drawables.brain_good_11];
        }
        if (name.equals("Нервы") && tone.equals("ok")) {
            return [Rez.Drawables.brain_ok_fly0, Rez.Drawables.brain_ok_fly1, Rez.Drawables.brain_ok_fly2, Rez.Drawables.brain_ok_fly3, Rez.Drawables.brain_ok_fly4, Rez.Drawables.brain_ok_0, Rez.Drawables.brain_ok_1, Rez.Drawables.brain_ok_2, Rez.Drawables.brain_ok_3, Rez.Drawables.brain_ok_4, Rez.Drawables.brain_ok_5, Rez.Drawables.brain_ok_6, Rez.Drawables.brain_ok_7, Rez.Drawables.brain_ok_8, Rez.Drawables.brain_ok_9, Rez.Drawables.brain_ok_10, Rez.Drawables.brain_ok_11];
        }
        if (name.equals("Нервы") && tone.equals("low")) {
            return [Rez.Drawables.brain_low_fly0, Rez.Drawables.brain_low_fly1, Rez.Drawables.brain_low_fly2, Rez.Drawables.brain_low_fly3, Rez.Drawables.brain_low_fly4, Rez.Drawables.brain_low_0, Rez.Drawables.brain_low_1, Rez.Drawables.brain_low_2, Rez.Drawables.brain_low_3, Rez.Drawables.brain_low_4, Rez.Drawables.brain_low_5, Rez.Drawables.brain_low_6, Rez.Drawables.brain_low_7, Rez.Drawables.brain_low_8, Rez.Drawables.brain_low_9, Rez.Drawables.brain_low_10, Rez.Drawables.brain_low_11];
        }
        if (name.equals("Сердце") && tone.equals("good")) {
            return [Rez.Drawables.heart_good_fly0, Rez.Drawables.heart_good_fly1, Rez.Drawables.heart_good_fly2, Rez.Drawables.heart_good_fly3, Rez.Drawables.heart_good_fly4, Rez.Drawables.heart_good_0, Rez.Drawables.heart_good_1, Rez.Drawables.heart_good_2, Rez.Drawables.heart_good_3, Rez.Drawables.heart_good_4, Rez.Drawables.heart_good_5, Rez.Drawables.heart_good_6, Rez.Drawables.heart_good_7];
        }
        if (name.equals("Сердце") && tone.equals("ok")) {
            return [Rez.Drawables.heart_ok_fly0, Rez.Drawables.heart_ok_fly1, Rez.Drawables.heart_ok_fly2, Rez.Drawables.heart_ok_fly3, Rez.Drawables.heart_ok_fly4, Rez.Drawables.heart_ok_0, Rez.Drawables.heart_ok_1, Rez.Drawables.heart_ok_2, Rez.Drawables.heart_ok_3, Rez.Drawables.heart_ok_4, Rez.Drawables.heart_ok_5, Rez.Drawables.heart_ok_6, Rez.Drawables.heart_ok_7];
        }
        if (name.equals("Сердце") && tone.equals("low")) {
            return [Rez.Drawables.heart_low_fly0, Rez.Drawables.heart_low_fly1, Rez.Drawables.heart_low_fly2, Rez.Drawables.heart_low_fly3, Rez.Drawables.heart_low_fly4, Rez.Drawables.heart_low_0, Rez.Drawables.heart_low_1, Rez.Drawables.heart_low_2, Rez.Drawables.heart_low_3, Rez.Drawables.heart_low_4, Rez.Drawables.heart_low_5, Rez.Drawables.heart_low_6, Rez.Drawables.heart_low_7];
        }
        if (name.equals("Дыхание") && tone.equals("good")) {
            return [Rez.Drawables.lungs_good_fly0, Rez.Drawables.lungs_good_fly1, Rez.Drawables.lungs_good_fly2, Rez.Drawables.lungs_good_fly3, Rez.Drawables.lungs_good_fly4, Rez.Drawables.lungs_good_0, Rez.Drawables.lungs_good_1, Rez.Drawables.lungs_good_2, Rez.Drawables.lungs_good_3, Rez.Drawables.lungs_good_4, Rez.Drawables.lungs_good_5, Rez.Drawables.lungs_good_6, Rez.Drawables.lungs_good_7, Rez.Drawables.lungs_good_8, Rez.Drawables.lungs_good_9, Rez.Drawables.lungs_good_10, Rez.Drawables.lungs_good_11];
        }
        if (name.equals("Дыхание") && tone.equals("ok")) {
            return [Rez.Drawables.lungs_ok_fly0, Rez.Drawables.lungs_ok_fly1, Rez.Drawables.lungs_ok_fly2, Rez.Drawables.lungs_ok_fly3, Rez.Drawables.lungs_ok_fly4, Rez.Drawables.lungs_ok_0, Rez.Drawables.lungs_ok_1, Rez.Drawables.lungs_ok_2, Rez.Drawables.lungs_ok_3, Rez.Drawables.lungs_ok_4, Rez.Drawables.lungs_ok_5, Rez.Drawables.lungs_ok_6, Rez.Drawables.lungs_ok_7, Rez.Drawables.lungs_ok_8, Rez.Drawables.lungs_ok_9, Rez.Drawables.lungs_ok_10, Rez.Drawables.lungs_ok_11];
        }
        if (name.equals("Дыхание") && tone.equals("low")) {
            return [Rez.Drawables.lungs_low_fly0, Rez.Drawables.lungs_low_fly1, Rez.Drawables.lungs_low_fly2, Rez.Drawables.lungs_low_fly3, Rez.Drawables.lungs_low_fly4, Rez.Drawables.lungs_low_0, Rez.Drawables.lungs_low_1, Rez.Drawables.lungs_low_2, Rez.Drawables.lungs_low_3, Rez.Drawables.lungs_low_4, Rez.Drawables.lungs_low_5, Rez.Drawables.lungs_low_6, Rez.Drawables.lungs_low_7, Rez.Drawables.lungs_low_8, Rez.Drawables.lungs_low_9, Rez.Drawables.lungs_low_10, Rez.Drawables.lungs_low_11];
        }
        return [];
    }
}
