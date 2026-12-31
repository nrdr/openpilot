#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_err_fun(double *nom_x, double *delta_x, double *out_4690730396352700982);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_5567484581302367735);
void car_H_mod_fun(double *state, double *out_193567752402851161);
void car_f_fun(double *state, double dt, double *out_707938458554629274);
void car_F_fun(double *state, double dt, double *out_5579562914015764355);
void car_h_25(double *state, double *unused, double *out_4880836962325941942);
void car_H_25(double *state, double *unused, double *out_4710124072781813679);
void car_h_24(double *state, double *unused, double *out_8285826937416574190);
void car_H_24(double *state, double *unused, double *out_6887338496388963652);
void car_h_30(double *state, double *unused, double *out_8518286490579964292);
void car_H_30(double *state, double *unused, double *out_7228457031289062306);
void car_h_26(double *state, double *unused, double *out_278022973686032848);
void car_H_26(double *state, double *unused, double *out_968620753907757455);
void car_h_27(double *state, double *unused, double *out_8499489592665266951);
void car_H_27(double *state, double *unused, double *out_8994692971236546093);
void car_h_29(double *state, double *unused, double *out_3780140441073150362);
void car_H_29(double *state, double *unused, double *out_7738688375603454490);
void car_h_28(double *state, double *unused, double *out_3497816325004421306);
void car_H_28(double *state, double *unused, double *out_2656289358533923916);
void car_h_31(double *state, double *unused, double *out_5482255119939305496);
void car_H_31(double *state, double *unused, double *out_342412651674405979);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}